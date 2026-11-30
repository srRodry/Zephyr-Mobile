#!/usr/bin/env python3
"""Check the production bitmap range helper at every boundary of a shader map."""

import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = r'''
#include <array>
#include <cassert>
#include <cstdint>
#include "xenia/base/bit_range.h"

int main() {
  std::array<uint64_t, 4> words{};
  for (size_t bit = 0; bit < 256; ++bit) {
    words.fill(0);
    words[bit / 64] = uint64_t{1} << (bit % 64);
    for (size_t start = 0; start <= 256; ++start) {
      for (size_t end = start; end <= 256; ++end) {
        assert(xe::bit_range::AnySetInRange(words.data(), start, end - start) ==
               (start <= bit && bit < end));
      }
    }
  }
}
'''

with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp) / "test.cc"
    exe = Path(tmp) / "test"
    source.write_text(SOURCE)
    subprocess.run(
        [os.environ.get("CXX", "c++"), "-std=c++20", "-O2", "-fsanitize=undefined",
         "-I", str(ROOT / "emulator-core/src/main/cpp/xenia/src"),
         str(source), "-o", str(exe)],
        check=True,
    )
    subprocess.run([str(exe)], check=True)
print("Vulkan constant ranges: all single-bit maps and intervals passed.")
