
# Native build for compose (arm64-v8a only). See ../../../BUILD.md for the
# toolchain requirements (CMake version is pinned via cmake.dir in
# local.properties and selected by the Gradle externalNativeBuild block).
cmake_minimum_required(VERSION 3.30.3)

project(xendroid LANGUAGES C CXX ASM)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

# Global compile options applied to every target in this build.
option(ZEPHYR_EDGE30_ULTRA "Dedicated Snapdragon SM8475 / Adreno 730 beta" OFF)
if(ZEPHYR_EDGE30_ULTRA)
    if(NOT ANDROID OR NOT ANDROID_ABI STREQUAL "arm64-v8a")
        message(FATAL_ERROR "Edge 30 Ultra build requires Android arm64-v8a")
    endif()
    # Qualcomm's shipping ISA, not the full optional Armv9/SVE feature set.
    # All X2/A710/A510 cores may execute this code; tuning never pins a thread.
    add_compile_options(-march=armv8.2-a+fp16+dotprod+lse -mtune=cortex-x2 -mno-outline-atomics)
    add_compile_definitions(ZEPHYR_EDGE30_ULTRA=1)
    message(STATUS "Zephyr target: Edge 30 Ultra SM8475; X2 tuning, inline LSE, no SVE")
else()
    add_compile_options(-march=armv8-a)
endif()
add_compile_options(-stdlib=libc++)
add_compile_options(-fno-omit-frame-pointer)
add_compile_options(-funwind-tables)

# 16 KB max page size: required for Android 15+ on arm64.
add_link_options(-Wl,-z,max-page-size=16384)

add_library(hardware_ProcessorInfo SHARED hardware_ProcessorInfo.cpp)
target_link_libraries(hardware_ProcessorInfo PRIVATE vulkan)

add_library(emu SHARED)
set_target_properties(emu PROPERTIES OUTPUT_NAME "e")

# Hide the static dependencies' symbols; only the JNI entry points are exported.
target_link_options(emu PRIVATE -Wl,--exclude-libs,ALL)

target_sources(emu
        PRIVATE
        aarch64_disasm.cpp
        xendroid.cpp
        xendroid_emu.cpp
        emulator.cpp
        emulator_xendroid.cpp
        xe_aaudio_audio_driver.cpp
        xe_aaudio_audio_system.cpp
        xe_android_disc_swap.cpp
        xe_android_hid.cpp
        xe_android_input_driver.cpp
        xe_android_message_box.cpp
        xe_android_text_input.cpp
        xe_android_util.cpp
        xe_opensles_audio_driver.cpp
        xe_opensles_audio_system.cpp
        xe_crash_record.cpp
        xe_system_xendroid.cpp
        xenia/src/xenia/app/emulator_window.cc
        xenia/src/xenia/ui/file_picker_android.cc
        xenia/src/xenia/ui/surface_android.cc
        cpuinfo.cpp
        vkapi.cpp
        vkutil.cpp
)

# Pre-flight: the GPU/UI shaders are compiled to SPIR-V at build time by
# xenia/tools/build/compile_shader_spirv.py, which needs these host tools.
# Validate them at configure time so a missing dependency is a clear, actionable
# error instead of a confusing Python failure deep inside the Ninja build.
set(_xe_vk_hint_dirs)
if(DEFINED ENV{VULKAN_SDK})
    list(APPEND _xe_vk_hint_dirs "$ENV{VULKAN_SDK}/bin" "$ENV{VULKAN_SDK}/Bin")
endif()
foreach(_tool glslangValidator spirv-opt spirv-dis)
    string(MAKE_C_IDENTIFIER "XE_TOOL_${_tool}" _tool_var)
    find_program(${_tool_var} NAMES ${_tool} HINTS ${_xe_vk_hint_dirs})
    if(NOT ${_tool_var})
        message(FATAL_ERROR
            "Shader toolchain: '${_tool}' not found.\n"
            "  It compiles the GPU/UI shaders to SPIR-V at build time.\n"
            "  Windows/macOS: install the Vulkan SDK (https://vulkan.lunarg.com) -- "
            "it sets VULKAN_SDK and ships glslangValidator/spirv-opt/spirv-dis.\n"
            "  Linux (Debian/Ubuntu): sudo apt install glslang-tools spirv-tools\n"
            "  Then ensure the tools are on PATH or under $VULKAN_SDK/bin. See BUILD.md.")
    endif()
endforeach()

# Regenerate the Vulkan SPIR-V shader bytecode at configure time. Edge's in-tree
# shader pipeline (xenia-shader-cc + slangc) can't run in the arm64 NDK cross
# build, so gpu/vulkan and ui/vulkan have their edge shader rules guarded off on
# Android (see those CMakeLists) and consume bytecode produced here by the host
# Python + system glslang toolchain validated just above. Incremental, so it is
# a near no-op once generated. Output dirs are git-ignored generated headers.
find_program(XE_PYTHON3 NAMES python3 python)
if(NOT XE_PYTHON3)
    message(FATAL_ERROR "python3 not found; required to generate SPIR-V shader bytecode.")
endif()
set(_xe_shader_root "${CMAKE_CURRENT_SOURCE_DIR}/xenia/src/xenia")
# The generator runs during configuration. Track sources and shared shader
# bodies so incremental builds regenerate SPIR-V after an edit.
set(_xe_shader_inputs)
foreach(_xe_shader_dir gpu ui)
    file(GLOB _xe_shader_dir_inputs CONFIGURE_DEPENDS
        "${_xe_shader_root}/${_xe_shader_dir}/shaders/*.slang"
        "${_xe_shader_root}/${_xe_shader_dir}/shaders/*.xesl"
        "${_xe_shader_root}/${_xe_shader_dir}/shaders/*.xesli"
        "${_xe_shader_root}/${_xe_shader_dir}/shaders/*.glsl"
        "${_xe_shader_root}/${_xe_shader_dir}/shaders/*.glsli"
        "${_xe_shader_root}/${_xe_shader_dir}/shaders/*.hlsli")
    list(APPEND _xe_shader_inputs ${_xe_shader_dir_inputs})
endforeach()
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${_xe_shader_inputs})
execute_process(
    COMMAND "${XE_PYTHON3}"
            "${CMAKE_CURRENT_SOURCE_DIR}/xenia/tools/build/gen_android_spirv.py"
            "${_xe_shader_root}/gpu/shaders"
            "${_xe_shader_root}/ui/shaders"
    RESULT_VARIABLE _xe_spirv_result
    OUTPUT_VARIABLE _xe_spirv_out)
message(STATUS "XenDroid SPIR-V shader bytecode: ${_xe_spirv_out}")
if(NOT _xe_spirv_result EQUAL 0)
    message(FATAL_ERROR "SPIR-V shader bytecode generation failed (exit ${_xe_spirv_result}).")
endif()

add_subdirectory(xenia EXCLUDE_FROM_ALL)

target_sources(xenia-ui-vulkan PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/third_party/winfg/src/framegen.cpp")
target_include_directories(xenia-ui-vulkan PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}")
add_subdirectory(third_party/lsfg-dxbc)
add_subdirectory(third_party/lsfg)
target_link_libraries(xenia-ui-vulkan PRIVATE xendroid-lsfg)
target_link_libraries(emu PRIVATE xendroid-lsfg)
find_program(XENDROID_GLSLANG glslangValidator REQUIRED)
find_package(Python3 COMPONENTS Interpreter REQUIRED)
set(XENDROID_COLOR_SPV "${CMAKE_CURRENT_BINARY_DIR}/xendroid_color_filter.spv")
set(XENDROID_COLOR_HEADER "${CMAKE_CURRENT_BINARY_DIR}/xendroid_color_filter.inc")
add_custom_command(OUTPUT "${XENDROID_COLOR_HEADER}"
    COMMAND "${XENDROID_GLSLANG}" -V --target-env vulkan1.0
        "${CMAKE_CURRENT_SOURCE_DIR}/xenia/src/xenia/ui/vulkan/shaders/xendroid_color_filter.comp" -o "${XENDROID_COLOR_SPV}"
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/../../../../tools/spirv-to-header.py"
        "${XENDROID_COLOR_SPV}" "${XENDROID_COLOR_HEADER}" xendroid_color_filter_spv
    DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/xenia/src/xenia/ui/vulkan/shaders/xendroid_color_filter.comp"
        "${CMAKE_CURRENT_SOURCE_DIR}/../../../../tools/spirv-to-header.py")
add_custom_target(xendroid-color-shader DEPENDS "${XENDROID_COLOR_HEADER}")
add_dependencies(xenia-ui-vulkan xendroid-color-shader)
target_include_directories(xenia-ui-vulkan PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")

add_subdirectory(xenia/third_party/libadrenotools EXCLUDE_FROM_ALL)

target_include_directories(emu PRIVATE
        xenia
        xenia/src
        xenia/third_party
        xenia/..
)

target_link_libraries(emu
        PRIVATE
        xenia-apu
        xenia-apu-nop
        xenia-base
        xenia-core
        xenia-cpu
        xenia-cpu-backend-a64
        xenia-gpu
        xenia-gpu-null
        xenia-gpu-vulkan
        xenia-hid
        xenia-hid-nop
        xenia-kernel
        xenia-ui
        xenia-ui-vulkan
        xenia-vfs
        aes_128
        capstone
        fmt
        dxbc
        discord-rpc
        glslang-spirv
        imgui
        libavcodec
        libavutil
        libavformat
        mspack
        snappy
        xxhash
        android
        dl
        log
        vulkan
        OpenSLES
        aaudio
        z
        pugixml
        xenia-patcher
        adrenotools
)

# Optional, on-device regression tool. Translates cached guest pixel shaders
# through both alpha variants without needing to boot a game or create a GPU.
option(XENDROID_BUILD_SHADER_REGRESSION "Build the SPIR-V alpha regression tool" OFF)
if(XENDROID_BUILD_SHADER_REGRESSION)
    add_executable(xendroid-shader-regression
            ../../../../tools/spirv_alpha_regression.cc)
    target_include_directories(xendroid-shader-regression PRIVATE
            xenia xenia/src xenia/third_party
            xenia/third_party/glslang
            xenia/third_party/Vulkan-Headers/include)
    target_link_libraries(xendroid-shader-regression PRIVATE
            xenia-gpu xenia-ui-vulkan android log)
endif()
