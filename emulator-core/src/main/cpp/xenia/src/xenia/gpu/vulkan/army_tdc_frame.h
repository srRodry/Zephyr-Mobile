#pragma once
#include <cstdint>
#include <cstring>

namespace xe::gpu::vulkan {
// Only publish bytes the shader changed. A guest CPU write to an unchanged
// byte in the export pool must survive, including within a changed word.
inline uint32_t PublishExportDelta(volatile uint8_t* guest,
                                   const uint8_t* before, const uint8_t* after,
                                   uint32_t size, bool sparse) {
  uint32_t changed = 0;
  uint32_t offset = 0;
  while (size - offset >= 8) {
    // Skip equal cache lines in sparse pools. For non-TDC runs retain
    // the original 8-byte comparisons and byte-wise publication.
    if (sparse && !(offset & 63) && size - offset >= 64 &&
        std::memcmp(before + offset, after + offset, 64) == 0) {
      offset += 64;
      continue;
    }
    uint64_t before_word, after_word;
    std::memcpy(&before_word, before + offset, sizeof(before_word));
    std::memcpy(&after_word, after + offset, sizeof(after_word));
    offset += 8;
    if (before_word == after_word) {
      continue;
    }
    for (uint32_t j = offset - 8; j < offset; ++j) {
      if (before[j] != after[j]) {
        guest[j] = after[j];
        ++changed;
      }
    }
  }
  for (; offset < size; ++offset) {
    if (before[offset] != after[offset]) {
      guest[offset] = after[offset];
      ++changed;
    }
  }
  return changed;
}

struct ArmyTdcWindow {
  uint64_t wait_ns = 0, export_wait_ns = 0, waits = 0;
  uint64_t read_bytes = 0, direct_bytes = 0, changed_bytes = 0;
  uint64_t invalid_ranges = 0, open_exports = 0, older_exports = 0;
};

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
