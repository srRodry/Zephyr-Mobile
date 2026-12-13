/**
 ******************************************************************************
 * Xenia : Xbox 360 Emulator Research Project                                 *
 ******************************************************************************
 * Copyright 2013 Ben Vanik. All rights reserved.                             *
 * Released under the BSD license - see LICENSE in the root for more details. *
 ******************************************************************************
 */

#include "xenia/cpu/entry_table.h"

#include <algorithm>
#include <utility>

namespace xe {
namespace cpu {

EntryTable::EntryTable() = default;
EntryTable::~EntryTable() = default;

Entry* EntryTable::Get(uint32_t address) {
  std::lock_guard lock(mutex_);
  const auto it = entries_.find(address);
  if (it == entries_.end() || it->second->status != Entry::STATUS_READY) {
    return nullptr;
  }
  return it->second.get();
}

Entry::Status EntryTable::GetOrCreate(uint32_t address, Entry** out_entry) {
  std::unique_lock lock(mutex_);
  auto [it, inserted] = entries_.try_emplace(address);
  if (inserted) {
    it->second = std::make_unique<Entry>(
        Entry{address, 0, Entry::STATUS_COMPILING, nullptr});
    *out_entry = it->second.get();
    return Entry::STATUS_NEW;
  }
  Entry* entry = it->second.get();
  *out_entry = entry;
  if (entry->status == Entry::STATUS_COMPILING) {
    ++waiters_;
    changed_.wait(lock, [entry] {
      return entry->status != Entry::STATUS_COMPILING;
    });
    --waiters_;
  }
  return entry->status;
}

bool EntryTable::Publish(Entry* entry, Function* function,
                         uint32_t end_address) {
  std::unique_lock lock(mutex_);
  if (entry->status != Entry::STATUS_COMPILING) {
    return false;
  }
  entry->function = function;
  entry->end_address = end_address;
  if (function && end_address >= entry->address) {
    ready_by_address_.emplace(entry->address, entry);
    max_span_ = std::max(max_span_, end_address - entry->address);
  }
  entry->status = function ? Entry::STATUS_READY : Entry::STATUS_FAILED;
  const bool notify = waiters_ != 0;
  lock.unlock();
  if (notify) changed_.notify_all();
  return function != nullptr;
}

void EntryTable::Delete(uint32_t address) {
  std::unique_lock lock(mutex_);
  auto it = entries_.find(address);
  if (it == entries_.end()) return;
  const bool compiling = it->second->status == Entry::STATUS_COMPILING;
  if (compiling) it->second->status = Entry::STATUS_FAILED;
  ready_by_address_.erase(address);
  retired_.push_back(std::move(it->second));
  entries_.erase(it);
  lock.unlock();
  if (compiling) changed_.notify_all();
}

std::vector<Function*> EntryTable::FindWithAddress(uint32_t address) {
  std::lock_guard lock(mutex_);
  std::vector<Function*> functions;
  // Overlapping entry points are valid. Preserve ascending search order
  // for longjmp while avoiding a full scan for each return site.
  const uint32_t low = address > max_span_ ? address - max_span_ : 0;
  for (auto it = ready_by_address_.lower_bound(low);
       it != ready_by_address_.end() && it->first <= address; ++it) {
    const Entry& entry = *it->second;
    if (address <= entry.end_address) {
      functions.push_back(entry.function);
    }
  }
  return functions;
}
}  // namespace cpu
}  // namespace xe
