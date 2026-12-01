#!/usr/bin/env python3
"""Check production ARM64 address selection and operand encoding on the host."""

import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "emulator-core/src/main/cpp/xenia"
XBYAK = NATIVE / "third_party/xbyak_aarch64"
header = (NATIVE / "src/xenia/cpu/backend/a64/a64_seq_util.h").read_text()
helpers = header[header.index("inline XReg ComputeMemoryAddress("):
                 header.index("// Emit w0 = zext32(")]
source = r'''
#include <cassert>
#include <cstdint>
#include "xbyak_aarch64/xbyak_aarch64.h"

using namespace Xbyak_aarch64;
namespace xe::memory {
size_t page_size = 4096;
size_t allocation_granularity() { return page_size; }
}
struct A64Emitter : CodeGenerator {
  Label label;
  Label& NewCachedLabel() { return label; }
  XReg GetMembaseReg() const { return x21; }
};
struct I64Op {
  bool is_constant;
  uint64_t value;
  uint64_t constant() const { return value; }
  XReg reg() const { return XReg(unsigned(value)); }
};
''' + helpers + r'''
uint32_t TestAccess(size_t page_size, I64Op guest, unsigned index,
                    size_t instruction_count, bool store) {
  xe::memory::page_size = page_size;
  A64Emitter emitter;
  const auto address = GuestMemoryOperand(emitter, guest);
  // Deliberately use the index register as the load destination.
  if (store) {
    emitter.str(emitter.w23, address);
  } else {
    emitter.ldr(emitter.w23, address);
  }
  emitter.ready();
  assert(emitter.getSize() == instruction_count * sizeof(uint32_t));
  const auto instruction = emitter.getCode<const uint32_t*>()[instruction_count - 1];
  assert(((instruction >> 16) & 31) == index);
  assert(((instruction >> 5) & 31) == 21);
  assert(((instruction >> 13) & 7) == 2);  // UXTW.
  assert(((instruction >> 12) & 1) == 0); // Byte index, no scaling.
  assert((instruction & 31) == 23);
  return instruction;
}
int main() {
  assert(TestAccess(4096, {false, 23}, 23, 1, false) == 0xB8774AB7u);
  TestAccess(4096, {false, 24}, 24, 1, true);
  TestAccess(16384, {false, 23}, 0, 6, false);
  TestAccess(4096, {true, 0xFFFFFFFF00001000u}, 0, 2, false);
  TestAccess(16384, {true, 0xFFFFFFFFE0000000u}, 0, 3, true);
}
'''

with tempfile.TemporaryDirectory(prefix="zephyr-a64-guest-memory-") as tmp:
    test = Path(tmp) / "test.cc"
    binary = Path(tmp) / "test"
    test.write_text(source)
    subprocess.run(
        [os.environ.get("CXX", "c++"), "-std=c++20", "-O1",
         "-Wno-deprecated", "-I", str(XBYAK), "-I", str(XBYAK / "xbyak_aarch64"),
         str(test),
         str(XBYAK / "src/xbyak_aarch64_impl.cpp"), "-o", str(binary)],
        check=True,
    )
    subprocess.run([str(binary)], check=True)
print("ARM64 guest memory: direct UXTW indexing and fallback encodings passed.")
