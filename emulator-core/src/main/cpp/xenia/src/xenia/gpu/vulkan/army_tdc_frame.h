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
    // Skip four adjacent unchanged cache lines at once in sparse pools.
    // A mismatch falls back to the existing 64-byte and 8-byte comparisons.
    if (sparse && !(offset & 255) && size - offset >= 256 &&
        std::memcmp(before + offset, after + offset, 256) == 0) {
      offset += 256;
      continue;
    }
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
#if defined(__GNUC__) && defined(__BYTE_ORDER__) && \
    __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
    if (sparse) {
      // Mark each nonzero XOR byte in its high bit. The masked addition
      // cannot carry between lanes (127 + 127 <= 254). Use the loaded
      // snapshot even for mixed words, avoiding another mapped GPU read.
      constexpr uint64_t low = 0x7F7F7F7F7F7F7F7Full;
      const uint64_t diff = before_word ^ after_word;
      uint64_t lanes = (((diff & low) + low) | diff) & ~low;
      if (lanes == ~low) {
        for (unsigned j = 0; j < 8; ++j) {
          guest[offset - 8 + j] = uint8_t(after_word >> (8 * j));
        }
        changed += 8;
      } else {
        while (lanes) {
          const unsigned j = unsigned(__builtin_ctzll(lanes)) >> 3;
          guest[offset - 8 + j] = uint8_t(after_word >> (8 * j));
          ++changed;
          lanes &= lanes - 1;
        }
      }
      continue;
    }
#endif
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

// The visibility/lighting CPU inputs need not all be tiny float targets.
// Observe compact, complete surfaces only. A tiled span can exceed the
// logical area, but a strip of a larger surface must never qualify.
constexpr bool ArmyWatchCompactResolve(uint64_t bits, uint32_t span,
                                       bool scaled, bool mapped,
                                       bool read_watch) {
  constexpr uint32_t limit = 256u * 1024u;
  return !scaled && mapped && read_watch && bits > 16u * 1024u * 8u &&
         bits <= limit * 8u && span <= limit && uint64_t(span) * 8 >= bits;
}

// Xenos TextureFormat values (6 bits). The low 24 bits of the uniform
// already carry four 6-bit integer scales. Use its free high byte for four
// fractional precision flags, one per swizzled channel. Sign 0 = unsigned.
constexpr uint32_t ArmyPrecisionFlags(uint32_t format, bool integer,
                                      uint8_t signs) {
  constexpr uint32_t formats = (1u << 2) | (1u << 6) | (1u << 8) |
                               (1u << 9) | (1u << 10) | (1u << 14);
  if (integer || format >= 32 || !(formats & (1u << format))) return 0;
  if (!signs) return 0x0F000000u;
  uint32_t result = 0;
  for (uint32_t i = 0; i < 4; ++i) {
    if (!(signs & (3u << (2 * i)))) result |= 1u << (24 + i);
  }
  return result;
}

// RB_BLENDCONTROL0. RGB replacement allows range conversion without
// clamping a negative source term needed for additive/subtractive blending.
constexpr bool ArmyReplaceRgb(uint32_t mask, uint32_t blend) {
  return (mask & 7) && (blend & 0x1FFFu) == 1;
}

// Only restore the source alpha factor if alpha itself is not being stored.
// Never change the storage scale for fixed-point render targets.
constexpr bool ArmyUsesSourceAlpha(uint32_t mask, uint32_t blend) {
  if (!(mask & 7) || (mask & 8)) return false;
  const uint32_t src = blend & 31, dst = (blend >> 8) & 31;
  return src == 6 || src == 7 || src == 16 || dst == 6 || dst == 7;
}

// Session A/B mask. Keep all baseline behavior at mode zero.
constexpr uint32_t ArmyEffectsMode(int32_t value) {
  return value >= 0 && value <= 7 ? uint32_t(value) : 0u;
}
// Only the first deferred export may use the shorter batch threshold.
constexpr uint32_t ArmyEarlySubmitDraws(int32_t configured, bool first) {
  return first && configured >= 1 && configured <= 32
             ? uint32_t(configured) : 32u;
}
static_assert(ArmyEarlySubmitDraws(8, true) == 8);
static_assert(ArmyEarlySubmitDraws(8, false) == 32);
static_assert(ArmyEarlySubmitDraws(0, true) == 32);
static_assert(ArmyEarlySubmitDraws(33, true) == 32);

constexpr bool ArmyAlphaPackEnabled(uint32_t mode) {
  return !(mode & 4u);
}
static_assert(ArmyEffectsMode(-1) == 0 && ArmyEffectsMode(8) == 0);
static_assert(ArmyEffectsMode(7) == 7);
static_assert(ArmyAlphaPackEnabled(0) && ArmyAlphaPackEnabled(3));
static_assert(!ArmyAlphaPackEnabled(4) && !ArmyAlphaPackEnabled(7));

constexpr bool ArmyReplaceAlpha(uint32_t write_mask, uint32_t blend) {
  // RB_BLENDCONTROL: ONE / ADD / ZERO for both RGB and alpha. Ignore
  // reserved bits. A blended source must keep its continuous alpha.
  return (write_mask & 8) && (blend & 0x1FFF1FFFu) == 0x00010001u;
}

// Restart a drained queue with a small first batch after a real stall.
// Keep later batches at the configured size and do not override zero (off)
// or a lower user/driver limit. Never delay publication of guest exports.
constexpr uint32_t ArmyRestartLimit(uint32_t configured, uint64_t submission,
                                    uint64_t drained, uint64_t stalled) {
  return configured > 64 && submission == drained && drained == stalled &&
                 stalled != 0
             ? 64
             : configured;
}

// Per-session interval clock. Separate from the 120-frame rolling counters.
struct ArmyFrameIntervals {
  uint64_t previous = 0;
  uint64_t ns[20] = {};
  unsigned count = 0;

  bool Record(uint64_t now) {
    if (!previous || now <= previous) {
      previous = now;
      count = 0;
      return false;
    }
    ns[count++] = now - previous;
    previous = now;
    if (count < 20) return false;
    count = 0;
    return true;
  }
};

struct ArmyTdcWindow {
  uint32_t submissions = 0, early = 0, compact = 0, cpu_seen = 0;
  uint32_t compact_copies = 0, hdr_writes = 0, alpha_packs = 0;
  uint32_t hdr_replaces = 0, blend_alpha = 0;
  uint32_t first_status = 0, first_size = 0, cache_only = 0;
  uint32_t watch_hits = 0, restarts = 0, mode_changes = 0;
  uint64_t wait_slot_ns[5] = {};
  uint64_t compact_bytes = 0;
  uint64_t wait_ns = 0, export_wait_ns = 0, waits = 0;
  uint64_t publish_delta_ns = 0;
  uint64_t first_wait_draws = 0, first_wait_lag = 0;
  uint32_t first_wait_count = 0, first_early = 0;
  uint64_t read_bytes = 0, direct_bytes = 0, changed_bytes = 0;
  uint32_t empty_ranges = 0, outside_ranges = 0, alias_ranges = 0;
  uint64_t invalid_ranges = 0, open_exports = 0, older_exports = 0;
};

struct ArmyTdcFrame {
  static constexpr uint32_t kMaskBytes = 640u * 352u;
  uint32_t mask = UINT32_MAX;
  bool exported = false;
  uint32_t wait_slot = 0;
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
