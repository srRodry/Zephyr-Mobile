#pragma once
#include <cstdint>

namespace xe::gpu::vulkan {
struct ArmyTdcFrame {
  static constexpr uint32_t kMaskBytes = 640u * 352u;
  uint32_t mask = UINT32_MAX;
  bool exported = false;
  uint32_t fills = 0, rejected = 0, duplicate_fetches = 0;

  // A second overlapping resolve consumes the candidate, even if it is
  // scaled or has an incompatible format. Unrelated targets may intervene.
  bool Consume(uint32_t address, uint32_t bytes) {
    if (mask == UINT32_MAX || !bytes ||
        uint64_t(address) + bytes <= mask ||
        uint64_t(mask) + kMaskBytes <= address) return false;
    bool exact = address == mask && bytes == kMaskBytes;
    mask = UINT32_MAX;
    return exact;
  }

  bool Refresh(bool always, bool selective) const {
    return always || (selective && exported);
  }
};
}  // namespace xe::gpu::vulkan
