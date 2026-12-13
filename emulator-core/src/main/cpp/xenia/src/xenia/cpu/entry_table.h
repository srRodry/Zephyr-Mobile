/**
 ******************************************************************************
 * Xenia : Xbox 360 Emulator Research Project                                 *
 ******************************************************************************
 * Copyright 2013 Ben Vanik. All rights reserved.                             *
 * Released under the BSD license - see LICENSE in the root for more details. *
 ******************************************************************************
 */

#ifndef XENIA_CPU_ENTRY_TABLE_H_
#define XENIA_CPU_ENTRY_TABLE_H_

#include <condition_variable>
#include <cstdint>
#include <map>
#include <memory>
#include <mutex>
#include <unordered_map>
#include <vector>

namespace xe {
namespace cpu {

class Function;

typedef struct Entry_t {
  typedef enum {
    STATUS_NEW = 0,
    STATUS_COMPILING,
    STATUS_READY,
    STATUS_FAILED,
  } Status;

  uint32_t address;
  uint32_t end_address;
  Status status;
  Function* function;
} Entry;

class EntryTable {
 public:
  EntryTable();
  ~EntryTable();

  Entry* Get(uint32_t address);
  Entry::Status GetOrCreate(uint32_t address, Entry** out_entry);
  // Finish the sole compile claim. A ready entry is immutable, including
  // its code pointer and end address. A removed claim cannot be published.
  bool Publish(Entry* entry, Function* function, uint32_t end_address);
  void Delete(uint32_t address);

  std::vector<Function*> FindWithAddress(uint32_t address);

 private:
  // No lock shared with the audio, GPU, or guest scheduler. Never enter
  // another subsystem while holding this mutex.
  std::mutex mutex_;
  std::condition_variable changed_;
  uint32_t waiters_ = 0;
  uint32_t max_span_ = 0;
  // Direct dispatch and return-site lookup have different access patterns.
  // The hash table owns entries. The ordered index only sees published
  // functions and refers to stable addresses across rehashes.
  std::unordered_map<uint32_t, std::unique_ptr<Entry>> entries_;
  std::map<uint32_t, Entry*> ready_by_address_;
  // Delete can race a compiler or waiter retaining the original claim.
  std::vector<std::unique_ptr<Entry>> retired_;
};

}  // namespace cpu
}  // namespace xe

#endif  // XENIA_CPU_ENTRY_TABLE_H_
