#include "xenia/gpu/vulkan/constant_delta.h"
#include <array>
#include <cassert>
#include <random>

int main() {
  using namespace xe::gpu::constant_delta;
  for (unsigned first = 0; first < 32; ++first) {
    uint32_t expected = 0;
    for (unsigned last = first; last < 32; ++last) {
      expected |= 1u << last;
      assert(SlotMask(first, last) == expected);
    }
  }
  std::mt19937 rng(360);
  for (unsigned n = 0; n <= 80; ++n) {
    for (unsigned pass = 0; pass < 1000; ++pass) {
      std::array<uint32_t, 82> old{}, guest{};
      for (auto& x : old) x = rng();
      old[1] = 0;
      old[2] = 0x7fc00001;
      auto expected = old;
      for (unsigned i = 1; i <= n; ++i) {
        if (pass % 3 && rng() % 5 == 0) expected[i] ^= 1u << (rng() % 32);
        if (pass == 1 && i == 1) expected[i] = 0x80000000;
        if (pass == 1 && i == 2) expected[i] = 0x7fc00002;
        guest[i] = __builtin_bswap32(expected[i]);
      }
      auto result = old;
      auto span = Update(result.data() + 1, guest.data() + 1, n,
          [](uint32_t* out, const uint32_t* in, unsigned size) {
            for (unsigned i = 0; i < size; ++i) out[i] = __builtin_bswap32(in[i]);
          });
      assert(result == expected && span.first + span.count <= n);
      if (n <= kMaxWords) assert((span.count == 0) == (expected == old));
      for (unsigned i = 0; i < n; ++i) {
        if (old[i + 1] != expected[i + 1])
          assert(i >= span.first && i < span.first + span.count);
      }
    }
  }
}
