#!/usr/bin/env python3
"""Check the production memexport bitmap and Vulkan coherency policy."""

import os
from pathlib import Path
import subprocess
import tempfile


GPU = (
    Path(__file__).resolve().parents[1]
    / "emulator-core/src/main/cpp/xenia/src/xenia/gpu"
)

SOURCE = r"""
#include <algorithm>
#include <array>
#include <bit>
#include <cassert>
#include <cstdint>
#include <deque>
#include <iterator>
#include <random>
#include "../base/zephyr_edge30_policy.h"
#include "vulkan/army_tdc_frame.h"
using xe::gpu::vulkan::ArmyEarlySubmitDraws;

struct SharedMemory {
  static constexpr uint32_t kBufferSize = 512u * 1024 * 1024;
  uint32_t page_size_log2() const { return shift; }
  uint32_t shift = 12;
};

// Unused renderer types required by the production class-body include.
struct Shader {
  struct ConstantRegisterMap {
    uint32_t vertex_fetch_bitmap[3]{};
  };
  ConstantRegisterMap constant_register_map() const { return {}; }
};
namespace xenos {
enum class FetchConstantType { kVertex };
struct xe_gpu_vertex_fetch_t {
  FetchConstantType type{};
  uint32_t address = 0;
  uint32_t size = 0;
};
}
constexpr unsigned XE_GPU_REG_COHER_STATUS_HOST = 0;
struct RegisterFile {
  uint32_t values[1]{};
  xenos::xe_gpu_vertex_fetch_t GetVertexFetch(uint32_t) const { return {}; }
};
namespace xe {
using std::size;
template <class T, size_t N>
constexpr size_t countof(const T (&array)[N]) { return size(array); }
bool bit_scan_forward(uint32_t value, uint32_t* bit) {
  *bit = std::countr_zero(value);
  return value != 0;
}
uint32_t clear_lowest_bit(uint32_t value) { return value & (value - 1); }
}

namespace cvars {
int32_t vulkan_submission_gpu_budget_ms = 0;
bool log_gpu_frame_time_breakdown = false;
bool vulkan_memexport_range_coherency = true;
bool vulkan_army_tdc_direct_delta = true;
int32_t vulkan_army_tdc_first_export_draws = 8;
bool vulkan_memexport_early_submit = false;
}
constexpr int VK_NULL_HANDLE = 0;

struct Tracker {
  xe::gpu::vulkan::ArmyTdcWindow army_window_;
  xe::gpu::vulkan::ArmyTdcFrame army_frame_;
  RegisterFile regs;
  RegisterFile* register_file_ = &regs;
  SharedMemory memory;
  SharedMemory* shared_memory_ = &memory;
  struct PendingMemexportReadback {
    uint64_t submission;
    uint32_t address;
    uint32_t size;
  };
  std::deque<PendingMemexportReadback> pending_memexport_readbacks_;
  struct {
    uint64_t memexport_range_fallbacks = 0;
    uint64_t memexport_range_skips = 0;
    uint64_t memexport_range_waits = 0;
    uint64_t memexport_early_submissions = 0;
  } vk_frame_sync_stats_;
  int shared_memory_host_and_edram_descriptor_set_ = VK_NULL_HANDLE;
  bool submission_open_ = true;
  bool scratch_buffer_used_ = false;
  bool memexport_readbacks_in_submission_ = false;
  uint32_t draws_since_submission_ = 0;
  bool frame_timestamp_mapping_ = false;
  double submission_gpu_ns_per_unit_ = 0;
  struct {
    uint32_t resolves = 0, texture_loads = 0;
    uint64_t texture_load_texels = 0, upload_bytes = 0;
  } submission_work_;
  uint32_t memexport_early_submissions_in_frame_ = 0;
  bool pipelines_ready = true;
  bool submit_succeeds = true;
  uint32_t submit_attempts = 0;
  bool CanEndSubmissionImmediately() const { return pipelines_ready; }
  bool EndSubmission(bool is_swap) {
    assert(!is_swap);
    ++submit_attempts;
    if (!submit_succeeds) {
      return false;
    }
    submission_open_ = false;
    memexport_readbacks_in_submission_ = false;
    return true;
  }
  void MaybeSubmitAfterDraw(uint32_t submission_draws);
  uint64_t current_submission = 8;
  uint64_t waited_submission = 0;
  uint32_t full_waits = 0;
  uint32_t deferred_flushes = 0;
  bool has_deferred_fences = false;
  bool device_lost_ = false;
  bool wait_succeeds = true;
  uint64_t GetCurrentSubmission() const { return current_submission; }
  bool HasDeferredFenceWrites() const { return has_deferred_fences; }
  void FlushDeferredFenceWrites() {
    if (has_deferred_fences) {
      has_deferred_fences = false;
      ++deferred_flushes;
    }
  }
  void ClearDeferredFenceWrites() { has_deferred_fences = false; }
  void CheckSubmissionCompletionAndDeviceLoss(uint64_t target) {
    waited_submission = target;
    if (wait_succeeds) {
      pending_memexport_readbacks_.clear();
      memexport_readbacks_pending_ = false;
      FlushDeferredFenceWrites();
    }
  }
  bool AwaitAllQueueOperationsCompletion() {
    ++full_waits;
    return true;
  }
  bool TryAwaitMemexportReadbacksForRange(uint32_t base, uint32_t size);
  bool AwaitPendingMemexportSubmissions();
#include "command_processor_memexport.inc"
};
#define VulkanCommandProcessor Tracker
// VULKAN_COHERENCY_IMPLEMENTATION
// VULKAN_EARLY_SUBMIT_IMPLEMENTATION
#undef VulkanCommandProcessor

constexpr uint32_t kBufferSize = SharedMemory::kBufferSize;
constexpr uint32_t kPageSize = 4096;
constexpr uint32_t kWordBytes = 64 * kPageSize;

struct Reference {
  std::array<uint64_t, Tracker::kMemexportPageCount / 64> words{};
  bool marked = false;

  void Update(uint32_t base, uint32_t size, bool written) {
    if (!size || base >= kBufferSize) {
      return;
    }
    const uint32_t end = base + std::min(size, kBufferSize - base);
    const uint32_t first_page = written ? base / kPageSize
                                       : (base + kPageSize - 1) / kPageSize;
    const uint32_t end_page = written ? (end + kPageSize - 1) / kPageSize
                                     : end / kPageSize;
    for (uint32_t page = first_page; page < end_page; ++page) {
      const uint64_t mask = uint64_t{1} << (page % 64);
      if (written) {
        words[page / 64] |= mask;
      } else {
        words[page / 64] &= ~mask;
      }
    }
    marked |= written;
  }

  bool Contains(uint32_t base, uint32_t size) const {
    if (!size || base >= kBufferSize || !marked) {
      return false;
    }
    const uint32_t end = base + std::min(size, kBufferSize - base);
    for (uint32_t page = base / kPageSize; page <= (end - 1) / kPageSize; ++page) {
      if (words[page / 64] & (uint64_t{1} << (page % 64))) {
        return true;
      }
    }
    return false;
  }
};

void CheckState(const Tracker& tracker, const Reference& reference) {
  assert(tracker.memexport_written_pages_ == reference.words);
  assert(tracker.any_memexport_pages_written_ == reference.marked);
  assert(tracker.memexport_await_pending_ == reference.marked);
  assert(!tracker.memexport_readbacks_pending_);
}

void CheckCoherency() {
  for (uint32_t shift : {12u, 14u, 16u}) {
    Tracker tracker;
    tracker.memory.shift = shift;
    const uint32_t page = 1u << shift;
    auto prepare = [&](uint64_t submission) {
      tracker.pending_memexport_readbacks_ = {{submission, page - 4, 8}};
      tracker.memexport_readbacks_pending_ = true;
      tracker.memexport_await_pending_ = true;
    };
    prepare(7);
    tracker.AwaitMemexportForCoherency(page * 2, 1);
    assert(tracker.memexport_readbacks_pending_ && tracker.memexport_await_pending_);
    assert(tracker.waited_submission == 0 && tracker.full_waits == 0);
    // The four-byte tail of the export shares this page with the CPU.
    tracker.has_deferred_fences = true;
    tracker.AwaitMemexportForCoherency(page * 2 - 1, 1);
    assert(tracker.waited_submission == 7 && tracker.full_waits == 0);
    assert(tracker.submission_open_ && !tracker.memexport_readbacks_pending_);
    assert(!tracker.memexport_await_pending_ && !tracker.has_deferred_fences);
    assert(tracker.deferred_flushes == 1);
    assert(tracker.vk_frame_sync_stats_.memexport_range_skips == 1);
    assert(tracker.vk_frame_sync_stats_.memexport_range_waits == 1);

    // Export in the still-open submission (8) closes and awaits only submission 8.
    prepare(7);
    tracker.pending_memexport_readbacks_.push_back({8, 3 * page, 4});
    tracker.submit_attempts = 0;
    tracker.AwaitMemexportForCoherency(page, 4);
    assert(tracker.submit_attempts == 1 && tracker.waited_submission == 8);
    assert(!tracker.memexport_readbacks_pending_ && tracker.full_waits == 0);
    tracker.submission_open_ = true;
    tracker.vk_frame_sync_stats_.memexport_range_fallbacks = 0;

    prepare(8);
    tracker.army_window_ = {};
    tracker.regs.values[0] = 0x83000000;
    tracker.AwaitMemexportForCoherency(page, 4);
    assert(tracker.waited_submission == 8 && !tracker.memexport_readbacks_pending_);
    assert(tracker.army_window_.first_size == 4 &&
           tracker.army_window_.first_status == 0x83000000 &&
           tracker.army_window_.cache_only == 1);
    tracker.submission_open_ = true;
    tracker.regs.values[0] = 0x83000200;
    prepare(6);
    tracker.AwaitMemexportForCoherency(page, 4);
    // Army direct-delta waits only for submission 6 (holding the newest export)
    // without forcing a split of 8 or waiting for unrelated submission 7.
    assert(tracker.full_waits == 0 && tracker.waited_submission == 6);
    assert(tracker.army_window_.cache_only == 1);
    assert(!tracker.memexport_readbacks_pending_ && tracker.submission_open_);
    // Closed submission right after early_memexport_submission still uses the
    // range-wait path without falling back to a full queue drain.
    prepare(7);
    tracker.submission_open_ = false;
    tracker.AwaitMemexportForCoherency(page, 4);
    assert(tracker.waited_submission == 7 && tracker.full_waits == 0);
    assert(!tracker.memexport_readbacks_pending_);
    tracker.submission_open_ = true;
    prepare(7);
    tracker.AwaitMemexportForCoherency(kBufferSize - 1, 2);
    assert(tracker.waited_submission == 7 && !tracker.memexport_readbacks_pending_);
    prepare(7);
    tracker.AwaitMemexportForCoherency(0, 0);
    assert(tracker.waited_submission == 7 && !tracker.memexport_readbacks_pending_);
    // Deferred fences without pending readbacks still flush via AwaitMemexportReadbacks.
    tracker.has_deferred_fences = true;
    assert(tracker.AwaitMemexportReadbacks("deferred fence flush"));
    assert(!tracker.has_deferred_fences && tracker.deferred_flushes == 2);
    prepare(7);
    tracker.shared_memory_host_and_edram_descriptor_set_ = 1;
    tracker.AwaitMemexportForCoherency(page * 2, 1);
    assert(tracker.full_waits == 1);
    tracker.shared_memory_host_and_edram_descriptor_set_ = VK_NULL_HANDLE;

    prepare(7);
    tracker.wait_succeeds = false;
    tracker.AwaitMemexportForCoherency(page, 1);
    assert(tracker.full_waits == 2 && tracker.memexport_readbacks_pending_);
    assert(tracker.vk_frame_sync_stats_.memexport_range_fallbacks == 5);
    tracker.wait_succeeds = true;
    prepare(7);
    cvars::vulkan_memexport_range_coherency = false;
    tracker.AwaitMemexportForCoherency(page * 2, 1);
    assert(tracker.full_waits == 3);
    cvars::vulkan_memexport_range_coherency = true;
  }
}

void CheckEarlySubmission() {
  {
    Tracker budget;
    budget.draws_since_submission_ = 16;
    budget.submission_gpu_ns_per_unit_ = 100000;
    cvars::vulkan_submission_gpu_budget_ms = 1;
    cvars::log_gpu_frame_time_breakdown = true;
    budget.MaybeSubmitAfterDraw(0);
    assert(budget.submit_attempts == 0);
    budget.frame_timestamp_mapping_ = true;
    budget.MaybeSubmitAfterDraw(0);
    assert(budget.submit_attempts == 1);
    assert(budget.memexport_early_submissions_in_frame_ == 0);
    cvars::vulkan_submission_gpu_budget_ms = 0;
    cvars::log_gpu_frame_time_breakdown = false;
  }
  // Preserve the existing generic 32-draw regression cases.
  cvars::vulkan_army_tdc_direct_delta = false;
  Tracker tracker;
  tracker.draws_since_submission_ = 32;
  tracker.memexport_readbacks_in_submission_ = true;
  tracker.MaybeSubmitAfterDraw(0);
  assert(tracker.submit_attempts == 0);
  cvars::vulkan_memexport_early_submit = true;
  tracker.memexport_readbacks_in_submission_ = false;
  tracker.MaybeSubmitAfterDraw(0);
  tracker.memexport_readbacks_in_submission_ = true;
  tracker.draws_since_submission_ = 31;
  tracker.MaybeSubmitAfterDraw(0);
  tracker.draws_since_submission_ = 32;
  tracker.scratch_buffer_used_ = true;
  tracker.MaybeSubmitAfterDraw(0);
  tracker.scratch_buffer_used_ = false;
  tracker.pipelines_ready = false;
  tracker.MaybeSubmitAfterDraw(0);
  tracker.pipelines_ready = true;
  tracker.submission_open_ = false;
  tracker.MaybeSubmitAfterDraw(0);
  assert(tracker.submit_attempts == 0);

  tracker.submission_open_ = true;
  tracker.submit_succeeds = false;
  tracker.MaybeSubmitAfterDraw(0);
  assert(tracker.submit_attempts == 1);
  assert(tracker.memexport_early_submissions_in_frame_ == 0);
  tracker.submit_succeeds = true;
  for (uint32_t i = 0; i < 4; ++i) {
    tracker.submission_open_ = true;
    tracker.memexport_readbacks_in_submission_ = true;
    tracker.MaybeSubmitAfterDraw(64);
    assert(!tracker.submission_open_);
  }
  assert(tracker.vk_frame_sync_stats_.memexport_early_submissions == 4);
  tracker.submission_open_ = true;
  tracker.memexport_readbacks_in_submission_ = true;
  tracker.MaybeSubmitAfterDraw(64);
  assert(tracker.submission_open_ && tracker.submit_attempts == 5);
  // A normal draw-limit split still runs after the early budget is spent.
  tracker.MaybeSubmitAfterDraw(32);
  assert(tracker.submit_attempts == 6);
  // A normal split also takes precedence while the early budget is unused.
  tracker.memexport_early_submissions_in_frame_ = 0;
  tracker.submission_open_ = true;
  tracker.memexport_readbacks_in_submission_ = true;
  tracker.MaybeSubmitAfterDraw(32);
  assert(tracker.submit_attempts == 7);
  assert(tracker.memexport_early_submissions_in_frame_ == 0);
  assert(tracker.vk_frame_sync_stats_.memexport_early_submissions == 4);
  assert(tracker.full_waits == 0 && tracker.waited_submission == 0);
  cvars::vulkan_army_tdc_direct_delta = true;

  // Exercise the extracted production method, not a duplicate policy.
  for (int limit : {0, 1, 8, 16, 32, 33}) {
    for (bool already_waited : {false, true}) {
      for (bool already_submitted : {false, true}) {
        for (bool army : {false, true}) {
          cvars::vulkan_army_tdc_direct_delta = army;
          cvars::vulkan_army_tdc_first_export_draws = limit;
          const bool first = army && !already_waited && !already_submitted;
          const uint32_t expected = first && limit >= 1 && limit <= 32
              ? uint32_t(limit) : 32u;
          for (uint32_t draws : {expected - 1, expected}) {
            Tracker candidate;
            candidate.army_frame_.wait_slot = already_waited ? 1 : 0;
            candidate.memexport_early_submissions_in_frame_ =
                already_submitted ? 1 : 0;
            candidate.memexport_readbacks_in_submission_ = true;
            candidate.draws_since_submission_ = draws;
            candidate.MaybeSubmitAfterDraw(0);
            assert(candidate.submit_attempts == uint32_t(draws == expected));
            assert(candidate.army_window_.first_early ==
                   uint32_t(first && draws == expected));
            assert(candidate.full_waits == 0);
          }
        }
      }
    }
  }
  cvars::vulkan_army_tdc_direct_delta = true;
  cvars::vulkan_army_tdc_first_export_draws = 8;
  cvars::vulkan_memexport_early_submit = false;
}

int main() {
  CheckCoherency();
  CheckEarlySubmission();
  constexpr std::array<uint32_t, 16> boundaries = {
      0, 1, kPageSize - 1, kPageSize, kPageSize + 1,
      kWordBytes - kPageSize, kWordBytes - 1, kWordBytes,
      kWordBytes + 1, kWordBytes + kPageSize, 2 * kWordBytes,
      kBufferSize - kPageSize, kBufferSize - 1, kBufferSize,
      kBufferSize + 1, UINT32_MAX,
  };

  Tracker tracker;
  Reference reference;
  for (auto base : boundaries) {
    for (auto size : boundaries) {
      tracker.ResetMemexportPages();
      reference = {};
      CheckState(tracker, reference);
      assert(!tracker.IsMemexportRange(base, size));
      tracker.MarkMemexportPagesWritten(base, size);
      reference.Update(base, size, true);
      CheckState(tracker, reference);

      for (auto query_base : boundaries) {
        for (auto query_size : boundaries) {
          assert(tracker.IsMemexportRange(query_base, query_size) ==
                 reference.Contains(query_base, query_size));
        }
      }
      for (auto clear_base : boundaries) {
        for (auto clear_size : boundaries) {
          auto cleared = tracker;
          auto expected = reference;
          cleared.ClearMemexportPages(clear_base, clear_size);
          expected.Update(clear_base, clear_size, false);
          CheckState(cleared, expected);
          assert(cleared.IsMemexportRange(base, size) == expected.Contains(base, size));
        }
      }
    }
  }

  std::mt19937 random(8475);
  for (uint32_t i = 0; i < 120000; ++i) {
    if (i % 16384 == 0) {
      tracker.ResetMemexportPages();
      reference = {};
    }
    const uint32_t base = uint32_t(random()) % kBufferSize;
    const uint32_t size = uint32_t(random()) % (i % 2 ? kWordBytes : 1024);
    switch (i % 5) {
      case 0:
      case 1:
        tracker.MarkMemexportPagesWritten(base, size);
        reference.Update(base, size, true);
        break;
      case 2:
      case 3:
        tracker.ClearMemexportPages(base, size);
        reference.Update(base, size, false);
        break;
      default:
        assert(tracker.IsMemexportRange(base, size) == reference.Contains(base, size));
        break;
    }
    CheckState(tracker, reference);
  }
}
"""


def main():
    with tempfile.TemporaryDirectory() as temporary_directory:
        directory = Path(temporary_directory)
        source = directory / "memexport_page_bitmap.cc"
        executable = directory / "memexport_page_bitmap"
        vulkan = (GPU / "vulkan/vulkan_command_processor.cc").read_text()
        start = vulkan.index("bool VulkanCommandProcessor::TryAwaitMemexportReadbacksForRange(")
        end = vulkan.index("\nvoid VulkanCommandProcessor::ApplyCompletedMemexportReadbacks(", start)
        early_start = vulkan.index("void VulkanCommandProcessor::MaybeSubmitAfterDraw(")
        early_end = vulkan.index(
            "\nbool VulkanCommandProcessor::EnsureMemexportRangeInDeviceBuffer(", early_start
        )
        source.write_text(
            SOURCE.replace("// VULKAN_COHERENCY_IMPLEMENTATION", vulkan[start:end])
            .replace("// VULKAN_EARLY_SUBMIT_IMPLEMENTATION", vulkan[early_start:early_end])
        )
        subprocess.run(
            [
                os.environ.get("CXX", "c++"),
                "-std=c++20",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-fsanitize=undefined",
                "-fno-sanitize-recover=undefined",
                "-I",
                GPU,
                source,
                "-o",
                executable,
            ],
            check=True,
        )
        subprocess.run([executable], check=True)
    print("Memexport: boundary cases, coherency, early submission and 120,000 mixed bitmap operations passed.")


if __name__ == "__main__":
    main()
