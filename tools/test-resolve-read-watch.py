#!/usr/bin/env python3
"""Compare production read-watch word queries with a per-page reference."""
from pathlib import Path
import os
import subprocess
import tempfile

gpu = Path(__file__).resolve().parents[1] / "emulator-core/src/main/cpp/xenia/src/xenia/gpu"
source = (gpu / "command_processor_resolve_readwatch.inc").read_text()
body = source[source.index("void MarkResolvePagesRead("):source.index("// Arms a resolve range")]
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    test = path / "readwatch.cc"
    test.write_text(r"""
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <memory>
#include <random>

struct SharedMemory { static constexpr uint32_t kBufferSize = 512u << 20; };
struct Tracker {
  std::unique_ptr<std::atomic<uint64_t>[]> resolve_read_pages_;
""" + body + r"""
};
int main() {
  constexpr uint32_t bytes = SharedMemory::kBufferSize, pages = bytes >> 12;
  Tracker tracker;
  tracker.MarkResolvePagesRead(0, UINT32_MAX);
  assert(!tracker.AnyResolvePageRead(0, UINT32_MAX));
  tracker.resolve_read_pages_ = std::make_unique<std::atomic<uint64_t>[]>(pages/64);
  std::mt19937 rng(109);
  for (uint32_t n = 0; n < 100000; ++n) {
    const uint32_t page = rng()%pages;
    const uint32_t base = page << 12;
    tracker.MarkResolvePagesRead(base, 1);
    uint32_t begin = base + int(rng()%800000)-400000, length = rng()%300000;
    bool expected = length && begin < base+4096 && uint64_t(begin)+length>base;
    assert(tracker.AnyResolvePageRead(begin,length)==expected);
    assert(tracker.AnyResolvePageRead(base+4095,1));
    assert(!tracker.AnyResolvePageRead(base,0));
    assert(!tracker.AnyResolvePageRead(base+4096,UINT32_MAX));
    tracker.resolve_read_pages_[page/64].store(0);
  }
  tracker.MarkResolvePagesRead(63*4096+4095,2);
  assert(tracker.AnyResolvePageRead(63*4096,1));
  assert(tracker.AnyResolvePageRead(64*4096,1));
  assert(!tracker.AnyResolvePageRead(0,63*4096));
  tracker.MarkResolvePagesRead(bytes-1,UINT32_MAX);
  assert(tracker.AnyResolvePageRead(bytes-1,UINT32_MAX));
  assert(!tracker.AnyResolvePageRead(bytes,UINT32_MAX));
}
""")
    subprocess.run([os.getenv("CXX", "c++"), "-std=c++20", "-O2", "-Wall", "-Werror",
                    "-fsanitize=undefined", "-fno-sanitize-recover=all", test,
                    "-o", path / "test"], check=True)
    subprocess.run([path / "test"], check=True)
    print("Resolve read watch: 100000 comparisons plus cross-word and wrap boundaries passed.")
