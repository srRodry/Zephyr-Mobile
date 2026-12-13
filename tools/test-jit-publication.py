#!/usr/bin/env python3
"""Exercise the production entry table across concurrent JIT and unload paths."""
import os
from pathlib import Path
import subprocess
import tempfile

src = Path(__file__).resolve().parents[1] / 'emulator-core/src/main/cpp/xenia/src'
with tempfile.TemporaryDirectory() as tmp:
    test = Path(tmp) / 'jit.cc'
    test.write_text(r"""
#include <atomic>
#include <cassert>
#include <thread>
#include <vector>
#include "xenia/cpu/entry_table.h"
#include "xenia/cpu/symbol.h"
namespace xe::cpu { class Function {public: uint32_t tag = 0;}; }
using namespace xe::cpu;
int main() {
  EntryTable table;
  constexpr uint32_t kCount = 4096, kThreads = 8;
  std::vector<Function> functions(kCount);
  std::atomic<uint32_t> owners{0}, at_start{0};
  std::vector<std::thread> threads;
  for (uint32_t t=0; t<kThreads; ++t) {
    threads.emplace_back([&]() {
      ++at_start;
      while (at_start.load() < kThreads) std::this_thread::yield();
      for (uint32_t i=0; i<kCount; ++i) {
        uint32_t addr = 0x83000000 + ((i * 8191) % kCount) * 16;
        Entry* slot;
        auto state = table.GetOrCreate(addr, &slot);
        if (state == Entry::STATUS_NEW) {
          ++owners;
          assert(!table.Get(addr));
          functions[i].tag = addr;
          if (!(i & 7)) std::this_thread::yield();
          if (i%17 == 0) {
            assert(!table.Publish(slot,nullptr,0));
            continue;
          }
          assert(table.Publish(slot, &functions[i], addr+12));
        } else if (i%17 == 0) {
          assert(state == Entry::STATUS_FAILED && !slot->function);
          continue;
        } else {
          assert(state == Entry::STATUS_READY);
        }
        assert(slot == table.Get(addr) && slot->function == &functions[i]);
        assert(slot->function->tag == addr && slot->end_address == addr+12);
      }
    });
  }
  for(auto& t : threads) t.join();
  assert(owners == kCount);
  Entry* old; Entry* current;
  assert(table.GetOrCreate(0x83CEDEBC,&old) == Entry::STATUS_NEW);
  table.Delete(0x83CEDEBC);
  assert(table.GetOrCreate(0x83CEDEBC,&current) == Entry::STATUS_NEW);
  assert(!table.Publish(old, &functions[1], 0x83CEDF00));
  assert(table.Publish(current, &functions[2], 0x83CEDF00));
  assert(table.Get(0x83CEDEBC) == current);
  assert(table.FindWithAddress(0x83CEDEFC) ==
         std::vector<Function*>{&functions[2]});
  table.Delete(0x83CEDEBC);
  assert(!table.Get(0x83CEDEBC) && table.FindWithAddress(0x83CEDEFC).empty());
  assert(table.GetOrCreate(0x83CEDEBC,&current) == Entry::STATUS_NEW);
  assert(table.Publish(current, &functions[3], 0x83CEDEBC));
  assert(table.FindWithAddress(0x83CEDEBC) ==
         std::vector<Function*>{&functions[3]});
  assert(table.FindWithAddress(0x83CEDEFC).empty());
  for (uint32_t addr : {0u, 4u, 16u, 0xFFFFFFFCu}) {
    assert(table.GetOrCreate(addr, &current) == Entry::STATUS_NEW);
    assert(table.Publish(current, &functions[addr==0?1:2],
                         addr>16 ? UINT32_MAX : addr+8));
  }
  assert((table.FindWithAddress(8) == std::vector<Function*>{
    &functions[1],&functions[2]}));
  assert(table.FindWithAddress(13).empty());
  assert(table.FindWithAddress(UINT32_MAX).size() == 1);
  table.Delete(4);
  assert(table.FindWithAddress(8).size() == 1);

  Symbol s(Symbol::Type::kFunction, nullptr, 0x83CEDEBC);
  std::thread producer([&]{s.set_name("ready"); s.set_status(Symbol::Status::kDefined);});
  while(s.status() != Symbol::Status::kDefined) std::this_thread::yield();
  assert(s.name() == "ready");
  producer.join();
}
""")
    exe = Path(tmp)/'jit'
    subprocess.run([os.getenv('CXX','c++'),'-std=c++20','-O2','-pthread',
                    '-Wall','-Wextra','-Werror','-fsanitize=undefined',
                    '-fno-sanitize-recover=undefined','-I',src,test,
                    src/'xenia/cpu/entry_table.cc','-o',exe],check=True)
    for attempt in range(5):
        subprocess.run([exe],check=True,timeout=20)
print("JIT: 163840 lookups, 20480 unique compile claims, failures, overlapping return sites, and unload/reload passed")
