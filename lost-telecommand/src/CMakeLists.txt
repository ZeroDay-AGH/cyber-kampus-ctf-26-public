cmake_minimum_required(VERSION 3.18)

project(lost_telecommand_firmware LANGUAGES C ASM)

set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_C_COMPILER_ID STREQUAL "GNU")
    message(FATAL_ERROR "P02B requires the Arm GNU arm-none-eabi compiler")
endif()

set(FIRMWARE_OUTPUT_DIR "${CMAKE_BINARY_DIR}/firmware")
file(MAKE_DIRECTORY "${FIRMWARE_OUTPUT_DIR}")

set(FIRMWARE_COMMON_SOURCES
    firmware/src/startup.S
    firmware/src/main.c
    firmware/src/uart.c
    firmware/src/ltcp.c
    firmware/src/mission.c
    firmware/src/crc16.c
    firmware/src/session.c
)

set(FIRMWARE_INCLUDE_DIR "${CMAKE_SOURCE_DIR}/firmware/include")
set(FIRMWARE_LINKER_SCRIPT "${CMAKE_SOURCE_DIR}/firmware/linker.ld")

function(configure_firmware_target target map_name)
    target_include_directories(${target} PRIVATE "${FIRMWARE_INCLUDE_DIR}")
    target_compile_options(${target} PRIVATE
        -mcpu=cortex-m3
        -mthumb
        $<$<COMPILE_LANGUAGE:C>:-std=c11>
        -Og
        -g3
        -ffreestanding
        -fno-builtin
        -fno-common
        -fno-stack-protector
        -ffunction-sections
        -fdata-sections
        -fno-unwind-tables
        -fno-asynchronous-unwind-tables
        $<$<COMPILE_LANGUAGE:C>:-Wall>
        $<$<COMPILE_LANGUAGE:C>:-Wextra>
        $<$<COMPILE_LANGUAGE:C>:-Werror>
        $<$<COMPILE_LANGUAGE:C>:-Wconversion>
        $<$<COMPILE_LANGUAGE:C>:-Wsign-conversion>
        $<$<COMPILE_LANGUAGE:C>:-Wshadow>
        $<$<COMPILE_LANGUAGE:C>:-Wstrict-prototypes>
        $<$<COMPILE_LANGUAGE:C>:-Wmissing-prototypes>
    )
    target_link_options(${target} PRIVATE
        -mcpu=cortex-m3
        -mthumb
        -nostdlib
        -Wl,--build-id=none
        -Wl,--gc-sections
        -Wl,-z,noexecstack
        -Wl,-Map=${FIRMWARE_OUTPUT_DIR}/${map_name}
        -T${FIRMWARE_LINKER_SCRIPT}
    )
    set_property(TARGET ${target} APPEND PROPERTY LINK_DEPENDS "${FIRMWARE_LINKER_SCRIPT}")
    set_target_properties(${target} PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY "${FIRMWARE_OUTPUT_DIR}"
        SUFFIX ""
    )
endfunction()

add_executable(obc.organizer.elf
    ${FIRMWARE_COMMON_SOURCES}
    firmware/src/anti_ai.c
)
configure_firmware_target(obc.organizer.elf obc.organizer.map)

add_executable(obc.no-anti-ai.elf ${FIRMWARE_COMMON_SOURCES})
configure_firmware_target(obc.no-anti-ai.elf obc.no-anti-ai.map)

set(PARTICIPANT_ELF "${FIRMWARE_OUTPUT_DIR}/obc.elf")
add_custom_command(
    OUTPUT "${PARTICIPANT_ELF}"
    COMMAND "${CMAKE_STRIP}" --strip-all --remove-section=.comment
            -o "${PARTICIPANT_ELF}" "$<TARGET_FILE:obc.organizer.elf>"
    DEPENDS obc.organizer.elf
    COMMENT "Deriving stripped P02B inspection ELF from the one organizer link"
    VERBATIM
)
add_custom_target(firmware_artifacts ALL DEPENDS "${PARTICIPANT_ELF}")
