// Host-only regression test for the production helper.
// c++ -std=c++17 -O2 -fsanitize=address,undefined tools/test-army-export-delta.cc -o /tmp/army-delta && /tmp/army-delta
#include "../emulator-core/src/main/cpp/xenia/src/xenia/gpu/vulkan/army_tdc_frame.h"
#include <cassert>
#include <cstdio>
#include <random>
#include <vector>

using namespace xe::gpu::vulkan;
int main() {
  std::mt19937 rng(109);
  size_t tests = 0;
  for (unsigned n : {0u, 1u, 7u, 8u, 9u, 63u, 64u, 65u, 255u,
                     256u, 257u, 4096u, 225280u}) {
    for (unsigned shift = 0; shift < 8; ++shift) {
      for (unsigned rate : {0u, 1u, 2u, 20u, 100u}) {
        for (bool sparse : {false, true}) {
          std::vector<uint8_t> before(n + shift + 8), after(before.size()),
              guest(before.size()), expected;
          for (auto& x : before) x = uint8_t(rng());
          after = before;
          // Guest CPU data may differ from the GPU's pre-export snapshot.
          for (auto& x : guest) x = uint8_t(rng());
          expected = guest;
          unsigned changed = 0;
          for (unsigned i = shift; i < shift + n; ++i) {
            if (rng() % 100 < rate) {
              after[i] = before[i] ^ 0xff;
              expected[i] = after[i];
              ++changed;
            }
          }
          assert(PublishExportDelta(guest.data() + shift, before.data() + shift,
                                    after.data() + shift, n, sparse) == changed);
          assert(guest == expected);
          ++tests;
        }
      }
    }
  }
  // Every lane mask, including low and high bits, with surrounding canaries.
  for (unsigned mask = 0; mask < 256; ++mask) {
    for (unsigned diff = 1; diff <= 255; ++diff) {
      uint8_t before[8] = {}, after[8] = {}, guest[10];
      std::memset(guest, 0x5A, sizeof(guest));
      unsigned count = 0;
      for (unsigned j = 0; j < 8; ++j) {
        if (mask & (1u << j)) {
          after[j] = uint8_t(diff);
          ++count;
        }
      }
      assert(PublishExportDelta(guest + 1, before, after, 8, true) == count);
      assert(guest[0] == 0x5A && guest[9] == 0x5A);
      for (unsigned j = 0; j < 8; ++j) {
        assert(guest[j + 1] == (after[j] ? after[j] : 0x5A));
      }
      ++tests;
    }
  }
  ArmyFrameIntervals clock;
  assert(!clock.Record(100));
  for (unsigned i = 1; i <= 240; ++i) {
    assert(clock.Record(100 + 7 * i) == (i % 20 == 0));
    assert(clock.ns[(i - 1) % 20] == 7);
  }
  assert(!clock.Record(42) && !clock.count);
  for (int mode = -1; mode <= 8; ++mode) {
    const uint32_t expected = mode >= 0 && mode <= 7 ? uint32_t(mode) : 0;
    assert(ArmyEffectsMode(mode) == expected);
    assert(ArmyAlphaPackEnabled(expected) == !(expected & 4u));
  }
  for (int limit = -1; limit <= 33; ++limit) {
    assert(ArmyEarlySubmitDraws(limit, false) == 32);
    assert(ArmyEarlySubmitDraws(limit, true) ==
           (limit >= 1 && limit <= 32 ? uint32_t(limit) : 32u));
  }
  std::printf("%zu differential publication cases passed\n", tests);
}
