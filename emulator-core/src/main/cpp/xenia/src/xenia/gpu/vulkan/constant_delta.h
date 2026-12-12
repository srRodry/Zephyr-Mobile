#pragma once

#include <cstdint>
#include <cstring>

namespace xe::gpu::constant_delta {

// Inclusive fetch slots 0..31. Neither shift can reach 32.
constexpr uint32_t SlotMask(uint32_t first, uint32_t last) {
  return (UINT32_MAX << first) & (UINT32_MAX >> (31 - last));
}

// Compare raw register bits, never floats. Snapshot guest data once, even if
// another thread rewrites the packet. Larger uploads retain the bulk path.
constexpr uint32_t kMaxWords = 64;

struct Span {
  uint32_t first;
  uint32_t count;
};

template <typename CopySwap>
inline Span Update(uint32_t* current, const uint32_t* source, uint32_t count,
                   CopySwap swap) {
  if (!count) return {0, 0};
  if (count > kMaxWords) {
    swap(current, source, count);
    return {0, count};
  }
  alignas(16) uint32_t snapshot[kMaxWords];
  swap(snapshot, source, count);
  if (std::memcmp(current, snapshot, count * sizeof(uint32_t)) == 0) {
    return {0, 0};
  }
  uint32_t first = 0;
  while (first < count && current[first] == snapshot[first]) ++first;
  while (count > first && current[count - 1] == snapshot[count - 1]) --count;
  std::memcpy(current + first, snapshot + first, (count - first) * sizeof(uint32_t));
  return {first, count - first};
}

}  // namespace xe::gpu::constant_delta
