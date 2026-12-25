#!/usr/bin/env python3
"""Run production quirk dispatch with a fake cvar backend, preserving user priority."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
base = root / 'emulator-core/src/main/cpp/xenia/src'
# Both native and manual swizzle paths must have produced the result
# before the precision fix is applied. Also guard against integer truncation.
fetch = (base / 'xenia/gpu/spirv_shader_translator_fetch.cc').read_text()
mask = fetch.index('if (is_pixel_shader() && cvars::spirv_texture_unorm8_precision)')
assert fetch.index('result[result_component_index] = sign_phi_op->getResultId()') < mask
scale = fetch.index('if (cvars::texture_integer_num_format)', mask)
for guard in ('24 + component', '0xFFFFFF00u', 'sample_flags'):
    assert guard in fetch[mask:scale]
assert '0x00FFFFFFu' in fetch[scale:scale + 500]
assert fetch.count('kSystemConstantTextureIntegerScaleBits') == 1
command = (base / 'xenia/gpu/vulkan/vulkan_command_processor.cc').read_text()
assert 'uint32_t(fetch.format), fetch.num_format, texture_signs' in command
config = (base / 'xenia/config.cc').read_text()
load = config.split('uint32_t LoadGameConfigForFile(', 1)[1].split('// Writes a temporary', 1)[0]
assert load.index('xe::game_quirks::Apply(title_id)') < load.index('const auto config = ParseConfig(game_config_path)')
assert load.index('const auto config = ParseConfig(game_config_path)') < load.index('config_var->LoadGameConfigValue(config_key_node.node())')

with tempfile.TemporaryDirectory(prefix='zephyr-army-quirk-') as directory:
    path = Path(directory)
    (path / 'xenia/base').mkdir(parents=True)
    (path / 'xenia/base/cvar.h').write_text(r'''
#pragma once
#include <string>
#include <unordered_map>
#include <type_traits>
namespace toml {
struct node {virtual ~node() = default;};
template<class T> struct value : node {T val; explicit value(T v): val(v) {}};
}
namespace cvar {
struct IConfigVar {virtual ~IConfigVar() = default; virtual void LoadGameConfigValue(const toml::node*) = 0;};
extern std::unordered_map<std::string, IConfigVar*>* ConfigVars;
}
''')
    (path / 'xenia/base/logging.h').write_text('#pragma once\n#define XELOGI(...) ((void)0)\n#define XELOGW(...) ((void)0)\n')
    (path / 'test.cc').write_text(r'''
#include <cassert>
#include <array>
#include <random>
#include "xenia/game_quirks.h"
#include "xenia/gpu/vulkan/army_tdc_frame.h"
#include "xenia/base/cvar.h"
namespace cvar {std::unordered_map<std::string, IConfigVar*>* ConfigVars = nullptr;}
template<class T> struct Var : cvar::IConfigVar {
 T current{}; int writes = 0;
 void LoadGameConfigValue(const toml::node* node) override {
   auto typed = dynamic_cast<const toml::value<T>*>(node);
   assert(typed); current = typed->val; ++writes;
 }
};
int main() {
 using xe::gpu::vulkan::ArmyTdcFrame;
 // The guest may have changed other bytes since the GPU snapshot.
 std::mt19937 random(454109);
 for (unsigned n = 0; n <= 512; ++n) {
   for (unsigned trial = 0; trial < 64; ++trial) {
     std::array<uint8_t, 544> before{}, after{}, guest{}, expected{};
     const unsigned start = trial % 16;
     for (unsigned i = 0; i < guest.size(); ++i) {
       guest[i] = expected[i] = random();
       before[i] = after[i] = random();
       if (i >= start && i < start + n && (random() % 64) < trial) {
         after[i] ^= 0x80;
         expected[i] = after[i];
       }
     }
     auto reference = guest;
     auto count = xe::gpu::vulkan::PublishExportDelta(
         reference.data()+start, before.data()+start, after.data()+start, n, false);
     auto fast = xe::gpu::vulkan::PublishExportDelta(
         guest.data()+start, before.data()+start, after.data()+start, n, true);
     assert(guest == expected && reference == expected && fast == count);
   }
 }
 using xe::gpu::vulkan::ArmyReplaceAlpha;
 using xe::gpu::vulkan::ArmyReplaceRgb;
 using xe::gpu::vulkan::ArmyUsesSourceAlpha;
 using xe::gpu::vulkan::ArmyPrecisionFlags;
 using xe::gpu::vulkan::ArmyRestartLimit;
 for (uint32_t fmt=0; fmt<64; ++fmt) {
   for (uint32_t signs=0; signs<256; ++signs) {
     for (int integer=0; integer<2; ++integer) {
       const uint32_t flags=ArmyPrecisionFlags(fmt,integer,signs);
       assert(!(flags & 0xf0ffffff));
       for (unsigned i=0;i<4;++i) {
         bool old=!integer && (fmt==2 || fmt==6 || fmt==8 || fmt==9 ||
                               fmt==10 || fmt==14) && ((signs>>(2*i))&3)==0;
         assert(bool(flags & (1u << (24+i)))==old);
       }
     }
   }
 }
 for (unsigned mask = 0; mask < 16; ++mask) {
   for (unsigned blend = 0; blend < 8192; ++blend) {
     auto src = blend%32, dst = blend/256;
     bool use = (mask & 7) && !(mask & 8) &&
       (src==6 || src==7 || src==16 || dst==6 || dst==7);
     assert(ArmyUsesSourceAlpha(mask,blend | 0x00010000)==use);
     assert(ArmyReplaceRgb(mask,blend | 0x00010000)==bool((mask & 7) && blend==1));
   }
 }
 assert(ArmyRestartLimit(192,33,33,33)==64);
 assert(ArmyRestartLimit(192,34,33,33)==192);
 assert(ArmyRestartLimit(192,33,33,32)==192);
 assert(ArmyRestartLimit(192,0,0,0)==192);
 assert(ArmyRestartLimit(32,33,33,33)==32);
 assert(ArmyRestartLimit(0,33,33,33)==0);
 using xe::gpu::vulkan::ArmyWatchCompactResolve;
 // No RGB-only draws, or blends using the unrounded alpha as a factor.
 for (unsigned mask = 0; mask < 256; ++mask) {
   assert(ArmyReplaceAlpha(mask, 0x00010001) == bool(mask & 8));
   assert(ArmyReplaceAlpha(mask, 0xE001E001) == bool(mask & 8));
   for (unsigned bit = 0; bit < 32; ++bit) {
     if ((bit % 16) < 13)
       assert(!ArmyReplaceAlpha(mask, 0x00010001 ^ (1u << bit)));
   }
 }
 constexpr unsigned cap = 256 * 1024;
 for (unsigned n : {0u, 16384u, 16385u, 65536u, 225280u, cap, cap+1}) {
   for (unsigned flags = 0; flags < 8; ++flags) {
     assert(ArmyWatchCompactResolve(n*8, n, flags&1, flags&2, flags&4)
         == (n > 16384 && n <= cap && flags == 6));
   }
 }
 assert(!ArmyWatchCompactResolve(65536*8, 16384, false, true, true));
 assert(!ArmyWatchCompactResolve(65536*8, cap+1, false, true, true));
 assert(!ArmyWatchCompactResolve(UINT64_MAX, cap, false, true, true));
 ArmyTdcFrame frame;
 constexpr uint32_t mask = 0x1D9D2000, bytes = ArmyTdcFrame::kMaskBytes;
 assert(bytes == 225280 && !frame.Consume(mask, bytes));
 frame.mask = mask;
 assert(!frame.Consume(mask - 4, 4));
 assert(!frame.Consume(mask + bytes, 1));
 assert(frame.Consume(mask, bytes));
 assert(!frame.Consume(mask, bytes));
 for (int delta = -8; delta <= 8; ++delta) {
   frame.mask = mask;
   assert(!frame.Consume(mask + delta, bytes - 1));
   assert(!frame.Consume(mask, bytes));
 }
 frame.mask = mask;
 assert(!frame.Refresh(false, true));
 frame.exported = true;
 assert(frame.Refresh(false, true) && !frame.Refresh(false, false));
 frame = {};
 assert(!frame.Consume(mask, bytes) && !frame.Refresh(false, true));
 assert(frame.Refresh(true, false));
 Var<bool> refresh, exports, fences, defer_fences, sep_int_lock, skip_shader, skip_pipeline;
 Var<bool> accurate_resolve, destination_packing, integer_fetch, frame_timing, pass_timing;
 Var<bool> selective_readback, neutralize_ssao, unorm8_precision, sanitize_hdr, range_coherency;
 Var<bool> early_submit, callsites, selective_refresh, float_filter, direct_delta;
 Var<bool> preserve_gpu, load_to_image, resolve_to_tex, clear_in_pass, partial_reload;
 Var<bool> depth_4x_as_1x, samples_as_pixels, implicit_lod, wrm_backoff;
 Var<int64_t> slow_submission, drain_window, drain_draws, mid_draws;
 Var<int64_t> ps_relaxed, vs_relaxed, yield_sleep, wrm_backoff_max;
 Var<std::string> resolve, visibility;
 std::unordered_map<std::string, cvar::IConfigVar*> variables{{"clear_memory_page_state", &refresh}};
 cvar::ConfigVars = &variables;
 assert(xe::game_quirks::Apply(0x454107F8) == 1);
 assert(refresh.current && refresh.writes == 1);
 // Other Army titles, Spider-Man and Forza must not receive this override.
 for (uint32_t title : {0x454108D8u, 0x454109ABu, 0x41560815u, 0x4D5309C9u}) {
   xe::game_quirks::Apply(title); assert(refresh.writes == 1);
 }
 variables.insert({{"vulkan_army_tdc_direct_delta", &direct_delta},
                   {"vulkan_army_tdc_refresh_exports", &selective_refresh},
                   {"vulkan_filter_float_constants", &float_filter},
                   {"memexport_enable", &exports}, {"memexport_await_fences", &fences},
                   {"memexport_defer_fences", &defer_fences},
                   {"separate_guest_interrupt_lock", &sep_int_lock},
                   {"vulkan_memexport_range_coherency", &range_coherency},
                   {"vulkan_memexport_early_submit", &early_submit},
                   {"occlusion_query", &visibility}, {"readback_resolve", &resolve}, {"async_shader_skip_draws", &skip_shader},
                   {"vulkan_async_skip_draws", &skip_pipeline},
                   {"accurate_resolve_number_formats", &accurate_resolve},
                   {"resolve_copy_dest_number_packing", &destination_packing},
                   {"texture_integer_num_format", &integer_fetch},
                   {"vulkan_army_tdc_selective_resolve_readback", &selective_readback},
                   {"vulkan_army_tdc_neutralize_ssao", &neutralize_ssao},
                   {"vulkan_sanitize_host_7e3_exports", &sanitize_hdr},
                   {"spirv_texture_unorm8_precision", &unorm8_precision},
                   {"shared_memory_preserve_gpu_writes", &preserve_gpu},
                   {"vulkan_texture_load_to_image", &load_to_image},
                   {"vulkan_direct_host_resolve_to_texture", &resolve_to_tex},
                   {"vulkan_resolve_clear_in_guest_pass", &clear_in_pass},
                   {"texture_partial_reload", &partial_reload},
                   {"vulkan_depth_4x_as_1x", &depth_4x_as_1x},
                   {"vulkan_samples_as_pixels_simple_ps", &samples_as_pixels},
                   {"spirv_texture_implicit_lod", &implicit_lod},
                   {"spirv_ps_relaxed_math", &ps_relaxed},
                   {"spirv_vs_relaxed_math", &vs_relaxed},
                   {"guest_yield_sleep_us", &yield_sleep},
                   {"wait_reg_mem_backoff", &wrm_backoff},
                   {"wait_reg_mem_backoff_max_us", &wrm_backoff_max},
                   {"log_gpu_frame_time_breakdown", &frame_timing},
                   {"log_gpu_frame_time_breakdown_passes", &pass_timing},
                   {"vulkan_log_slow_submission_ms", &slow_submission},
                   {"vulkan_mid_frame_submission_draws", &mid_draws},
                   {"vulkan_drained_submission_window", &drain_window},
                   {"vulkan_drained_submission_draws", &drain_draws},
                   {"vulkan_frame_sync_callsite_stats", &callsites}});
 for (uint32_t title : {0x454107F8u, 0x454108D8u, 0x41560815u}) {
   xe::game_quirks::Apply(title);
   assert(!selective_refresh.writes && !float_filter.writes && !direct_delta.writes);
   assert(exports.writes == 0 && fences.writes == 0 && defer_fences.writes == 0 &&
          sep_int_lock.writes == 0 && skip_shader.writes == 0 &&
          skip_pipeline.writes == 0 && resolve.writes == 0);
   assert(visibility.writes == 0 && selective_readback.writes == 0 && neutralize_ssao.writes == 0 &&
          unorm8_precision.writes == 0 && sanitize_hdr.writes == 0 &&
          range_coherency.writes == 0 && early_submit.writes == 0);
   assert(accurate_resolve.writes == 0 && destination_packing.writes == 0 &&
          integer_fetch.writes == 0 && frame_timing.writes == 0 && pass_timing.writes == 0 &&
          mid_draws.writes == 0 && slow_submission.writes == 0 && drain_window.writes == 0 && drain_draws.writes == 0 && callsites.writes == 0);
 }
 Var<bool> terrain;
 Var<int64_t> threshold;
 variables.insert({{"depth_float24_convert_in_pixel_shader", &terrain},
                   {"readback_resolve_uma_read_watch_min_kb", &threshold}});
 assert(xe::game_quirks::Apply(0x4D5307F1) == 2);
 assert(terrain.current && threshold.current == 64);
 assert(xe::game_quirks::Apply(0x454109AB) == 38);
 assert(!selective_refresh.writes && direct_delta.writes == 1 && direct_delta.current);
 assert(!float_filter.writes);
 assert(visibility.current == "fast");
 assert(defer_fences.writes == 1 && defer_fences.current);
 assert(sep_int_lock.writes == 1 && sep_int_lock.current);
 assert(drain_window.writes == 1 && drain_window.current == 4);
 assert(mid_draws.writes == 1 && mid_draws.current == 768);
 assert(drain_draws.writes == 1 && drain_draws.current == 384);
 assert(callsites.writes == 1 && !callsites.current);
 assert(sanitize_hdr.writes == 1 && sanitize_hdr.current);
 assert(range_coherency.writes == 1 && range_coherency.current);
 assert(early_submit.writes == 1 && early_submit.current);
 assert(slow_submission.writes == 1 && slow_submission.current == 0);
 assert(selective_readback.current && neutralize_ssao.current && unorm8_precision.current && unorm8_precision.writes == 1);
 assert(accurate_resolve.current && destination_packing.current && integer_fetch.current);
 assert(preserve_gpu.current && load_to_image.current && resolve_to_tex.current && clear_in_pass.current);
 assert(partial_reload.current && depth_4x_as_1x.current && samples_as_pixels.current && implicit_lod.current);
 assert(ps_relaxed.current == 3 && vs_relaxed.current == 1 && yield_sleep.current == 50);
 assert(wrm_backoff.current && wrm_backoff_max.current == 200);
 assert(frame_timing.writes == 1 && !frame_timing.current && pass_timing.writes == 1 && !pass_timing.current);
 assert(exports.current && fences.current && resolve.current == "uma");
 assert(skip_shader.writes == 1 && !skip_shader.current);
 assert(skip_pipeline.writes == 1 && !skip_pipeline.current);
 // Config.cc applies the user's game file after dispatch; it must still win.
 toml::value<bool> explicit_user_override(false);
 refresh.LoadGameConfigValue(&explicit_user_override);
 assert(!refresh.current);
 cvar::ConfigVars = nullptr;
 assert(xe::game_quirks::Apply(0x454107F8) == 0);
}
''')
    compiler = os.environ.get('CXX') or shutil.which('clang++') or 'g++'
    binary = path / 'test'
    subprocess.run([compiler, '-std=c++20', '-O2', '-fsanitize=undefined',
                    '-fno-sanitize-recover=undefined', '-I', str(path), '-I', str(base),
                    str(base / 'xenia/game_quirks.cc'), str(path / 'test.cc'),
                    '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('Army quirks: original page refresh and TDC GPU compatibility are scoped separately.')
