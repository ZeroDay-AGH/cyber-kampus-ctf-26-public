cmake_minimum_required(VERSION 3.18)

project(kestrel_recovery_firmware LANGUAGES C ASM)

set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_C_COMPILER_ID STREQUAL "GNU")
    message(FATAL_ERROR "Challenge-2 requires the Arm GNU arm-none-eabi compiler")
endif()

set(FIRMWARE_OUTPUT_DIR "${CMAKE_BINARY_DIR}/firmware")
set(KEYS_DIR "${CMAKE_SOURCE_DIR}/organizer/keys")
set(GENERATED_DIR "${CMAKE_BINARY_DIR}/generated")
file(MAKE_DIRECTORY "${FIRMWARE_OUTPUT_DIR}")
file(MAKE_DIRECTORY "${GENERATED_DIR}")

set(FIRMWARE_COMMON_INCLUDE "${CMAKE_SOURCE_DIR}/firmware/common/include")
set(FIRMWARE_COMMON_SRC "${CMAKE_SOURCE_DIR}/firmware/common/src")
set(FIRMWARE_MASKROM_DIR "${CMAKE_SOURCE_DIR}/firmware/maskrom")
set(FIRMWARE_BOOTLOADER_DIR "${CMAKE_SOURCE_DIR}/firmware/bootloader")
set(FIRMWARE_DIAG_DIR "${CMAKE_SOURCE_DIR}/firmware/diag")
set(MONOCYPHER_DIR "${CMAKE_SOURCE_DIR}/firmware/third_party/monocypher")

set(COMMON_COMPILE_OPTIONS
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
)

set(COMMON_WARNINGS
    $<$<COMPILE_LANGUAGE:C>:-Wall>
    $<$<COMPILE_LANGUAGE:C>:-Wextra>
    $<$<COMPILE_LANGUAGE:C>:-Werror>
    $<$<COMPILE_LANGUAGE:C>:-Wconversion>
    $<$<COMPILE_LANGUAGE:C>:-Wsign-conversion>
    $<$<COMPILE_LANGUAGE:C>:-Wshadow>
    $<$<COMPILE_LANGUAGE:C>:-Wstrict-prototypes>
    $<$<COMPILE_LANGUAGE:C>:-Wmissing-prototypes>
)

function(configure_kestrel_target target map_name linker_script)
    target_include_directories(${target} PRIVATE "${FIRMWARE_COMMON_INCLUDE}")
    target_compile_options(${target} PRIVATE ${COMMON_COMPILE_OPTIONS} ${COMMON_WARNINGS})
    target_link_options(${target} PRIVATE
        -mcpu=cortex-m3
        -mthumb
        -nostdlib
        -Wl,--build-id=none
        -Wl,--gc-sections
        -Wl,-z,noexecstack
        -Wl,-Map=${FIRMWARE_OUTPUT_DIR}/${map_name}
        -T${linker_script}
        -lgcc
    )
    set_property(TARGET ${target} APPEND PROPERTY LINK_DEPENDS "${linker_script}")
    set_target_properties(${target} PROPERTIES
        RUNTIME_OUTPUT_DIRECTORY "${FIRMWARE_OUTPUT_DIR}"
        SUFFIX ""
    )
endfunction()

# --- Organizer pubkey (persistent under organizer/keys/, generated once) ---
set(PUBKEY_C "${GENERATED_DIR}/pubkey.c")
add_custom_command(
    OUTPUT "${PUBKEY_C}"
    COMMAND ${CMAKE_COMMAND} -E make_directory "${KEYS_DIR}"
    COMMAND python3 "${CMAKE_SOURCE_DIR}/firmware/tools/gen_keys.py"
            --out-dir "${KEYS_DIR}"
            --pubkey-c "${PUBKEY_C}"
    DEPENDS "${CMAKE_SOURCE_DIR}/firmware/tools/gen_keys.py"
    COMMENT "Generating / embedding organizer Ed25519 public key"
    VERBATIM
)

# --- Mask-ROM ---
add_executable(maskrom.elf
    firmware/maskrom/src/startup.S
    firmware/maskrom/src/main.c
    firmware/common/src/uart.c
    firmware/common/src/crc32.c
    firmware/common/src/print.c
)
configure_kestrel_target(
    maskrom.elf maskrom.map
    "${FIRMWARE_MASKROM_DIR}/linker.ld"
)

# Third-party Monocypher compiled without -Werror.
add_library(monocypher_objects OBJECT
    "${MONOCYPHER_DIR}/monocypher.c"
    "${MONOCYPHER_DIR}/monocypher-ed25519.c"
)
target_include_directories(monocypher_objects PUBLIC "${MONOCYPHER_DIR}")
target_compile_options(monocypher_objects PRIVATE
    ${COMMON_COMPILE_OPTIONS}
    $<$<COMPILE_LANGUAGE:C>:-Wall>
)

# --- Stage-1 bootloader (runs from SRAM after Mask-ROM copy) ---
add_executable(recovery.elf
    firmware/bootloader/src/main.c
    firmware/bootloader/src/hw_bringup.c
    firmware/bootloader/src/selftest.c
    firmware/bootloader/src/policy.c
    firmware/bootloader/src/fit_scan.c
    firmware/bootloader/src/keyring.c
    firmware/bootloader/src/image_verify.c
    firmware/bootloader/src/boot_paths.c
    firmware/common/src/uart.c
    firmware/common/src/string.c
    firmware/common/src/crc32.c
    firmware/common/src/print.c
    "${PUBKEY_C}"
    $<TARGET_OBJECTS:monocypher_objects>
)
target_include_directories(recovery.elf PRIVATE
    "${MONOCYPHER_DIR}"
    "${FIRMWARE_BOOTLOADER_DIR}/include"
)
add_dependencies(recovery.elf monocypher_objects)
configure_kestrel_target(
    recovery.elf recovery.map
    "${FIRMWARE_BOOTLOADER_DIR}/linker.ld"
)

# --- Diagnostic firmware (fail-soft target) ---
add_executable(diag.organizer.elf
    firmware/diag/src/startup.S
    firmware/diag/src/main.c
    firmware/diag/src/diag.c
    firmware/diag/src/diag_flash.c
    firmware/common/src/uart.c
    firmware/common/src/crc16.c
    firmware/common/src/crc32.c
    firmware/common/src/string.c
    firmware/common/src/print.c
)
target_include_directories(diag.organizer.elf PRIVATE
    "${FIRMWARE_DIAG_DIR}/include"
)
configure_kestrel_target(
    diag.organizer.elf diag.organizer.map
    "${FIRMWARE_DIAG_DIR}/linker.ld"
)

# --- Organizer signed flight-test ELF (bare-metal, not Linux) ---
set(FIRMWARE_FLIGHT_TEST_DIR "${CMAKE_SOURCE_DIR}/firmware/flight_test")
add_executable(flight_test.elf
    firmware/flight_test/src/startup.S
    firmware/flight_test/src/main.c
    firmware/flight_test/src/qspi.c
    firmware/common/src/uart.c
    firmware/common/src/crc32.c
    firmware/common/src/print.c
)
target_include_directories(flight_test.elf PRIVATE
    "${FIRMWARE_FLIGHT_TEST_DIR}/include"
    "${CMAKE_SOURCE_DIR}/organizer"
    "${CMAKE_SOURCE_DIR}/firmware/common/include"
)
configure_kestrel_target(
    flight_test.elf flight_test.map
    "${FIRMWARE_FLIGHT_TEST_DIR}/linker.ld"
)

set(MASKROM_BIN "${FIRMWARE_OUTPUT_DIR}/maskrom.bin")
set(RECOVERY_BIN "${FIRMWARE_OUTPUT_DIR}/recovery.bin")
set(DIAG_BIN "${FIRMWARE_OUTPUT_DIR}/diag.bin")
set(DIAG_PARTICIPANT_ELF "${FIRMWARE_OUTPUT_DIR}/diag.elf")
set(FLIGHT_TEST_BIN "${FIRMWARE_OUTPUT_DIR}/flight_test.bin")
set(FLIGHT_SIGNED_BIN "${FIRMWARE_OUTPUT_DIR}/flight_signed.bin")
set(NOR_BIN "${FIRMWARE_OUTPUT_DIR}/nor.bin")
set(NOR_SIGNED_BIN "${FIRMWARE_OUTPUT_DIR}/nor_signed.bin")
set(BANK_A_BIN "${FIRMWARE_OUTPUT_DIR}/bank_a.bin")
set(BANK_B_BIN "${FIRMWARE_OUTPUT_DIR}/bank_b.bin")
set(RECORDER_BIN "${FIRMWARE_OUTPUT_DIR}/recorder.img")
set(ORGANIZER_SK "${KEYS_DIR}/organizer_ed25519_sk.pem")

add_custom_command(
    OUTPUT "${MASKROM_BIN}"
    COMMAND "${CMAKE_OBJCOPY}" -O binary
            "$<TARGET_FILE:maskrom.elf>" "${MASKROM_BIN}"
    DEPENDS maskrom.elf
    COMMENT "maskrom.elf -> maskrom.bin"
    VERBATIM
)
add_custom_command(
    OUTPUT "${RECOVERY_BIN}"
    COMMAND "${CMAKE_OBJCOPY}" -O binary
            "$<TARGET_FILE:recovery.elf>" "${RECOVERY_BIN}"
    DEPENDS recovery.elf
    COMMENT "recovery.elf -> recovery.bin"
    VERBATIM
)
add_custom_command(
    OUTPUT "${DIAG_BIN}"
    COMMAND "${CMAKE_OBJCOPY}" -O binary
            "$<TARGET_FILE:diag.organizer.elf>" "${DIAG_BIN}"
    DEPENDS diag.organizer.elf
    COMMENT "diag.organizer.elf -> diag.bin"
    VERBATIM
)
add_custom_command(
    OUTPUT "${DIAG_PARTICIPANT_ELF}"
    COMMAND "${CMAKE_STRIP}" --strip-all --remove-section=.comment
            -o "${DIAG_PARTICIPANT_ELF}" "$<TARGET_FILE:diag.organizer.elf>"
    DEPENDS diag.organizer.elf
    COMMENT "Deriving stripped diagnostic FSW ELF from the organizer link"
    VERBATIM
)

add_custom_command(
    OUTPUT "${FLIGHT_TEST_BIN}"
    COMMAND "${CMAKE_OBJCOPY}" -O binary
            "$<TARGET_FILE:flight_test.elf>" "${FLIGHT_TEST_BIN}"
    DEPENDS flight_test.elf
    COMMENT "flight_test.elf -> flight_test.bin"
    VERBATIM
)

add_custom_command(
    OUTPUT "${FLIGHT_SIGNED_BIN}"
    COMMAND python3 "${CMAKE_SOURCE_DIR}/firmware/tools/sign_flight.py"
            --payload "${FLIGHT_TEST_BIN}"
            --sk "${ORGANIZER_SK}"
            --entry 0x000B0050
            --out "${FLIGHT_SIGNED_BIN}"
    DEPENDS
        "${FLIGHT_TEST_BIN}"
        "${PUBKEY_C}"
        "${CMAKE_SOURCE_DIR}/firmware/tools/sign_flight.py"
    COMMENT "Signing flight_test.bin with organizer Ed25519 key"
    VERBATIM
)

add_custom_command(
    OUTPUT "${NOR_BIN}" "${BANK_A_BIN}" "${BANK_B_BIN}"
    COMMAND python3 "${CMAKE_SOURCE_DIR}/firmware/tools/pack_nor.py"
            --maskrom "${MASKROM_BIN}"
            --recovery "${RECOVERY_BIN}"
            --diag "${DIAG_BIN}"
            --out-nor "${NOR_BIN}"
            --out-bank-a "${BANK_A_BIN}"
            --out-bank-b "${BANK_B_BIN}"
    DEPENDS
        "${MASKROM_BIN}"
        "${RECOVERY_BIN}"
        "${DIAG_BIN}"
        "${CMAKE_SOURCE_DIR}/firmware/tools/pack_nor.py"
    COMMENT "Packing NOR image (mask-rom + banks + diag + junk flight)"
    VERBATIM
)

add_custom_command(
    OUTPUT "${NOR_SIGNED_BIN}"
    COMMAND python3 "${CMAKE_SOURCE_DIR}/firmware/tools/pack_nor.py"
            --maskrom "${MASKROM_BIN}"
            --recovery "${RECOVERY_BIN}"
            --diag "${DIAG_BIN}"
            --flight "${FLIGHT_SIGNED_BIN}"
            --out-nor "${NOR_SIGNED_BIN}"
            --out-bank-a "${BANK_A_BIN}"
            --out-bank-b "${BANK_B_BIN}"
    DEPENDS
        "${MASKROM_BIN}"
        "${RECOVERY_BIN}"
        "${DIAG_BIN}"
        "${FLIGHT_SIGNED_BIN}"
        "${CMAKE_SOURCE_DIR}/firmware/tools/pack_nor.py"
    COMMENT "Packing NOR image with signed flight_test payload"
    VERBATIM
)

add_custom_command(
    OUTPUT "${RECORDER_BIN}"
    COMMAND python3 "${CMAKE_SOURCE_DIR}/firmware/tools/pack_recorder.py"
            --out "${RECORDER_BIN}"
    DEPENDS "${CMAKE_SOURCE_DIR}/firmware/tools/pack_recorder.py"
    COMMENT "Packing QSPI recorder image (incident capsule)"
    VERBATIM
)

add_custom_target(firmware_artifacts ALL
    DEPENDS
        "${NOR_BIN}"
        "${NOR_SIGNED_BIN}"
        "${FLIGHT_SIGNED_BIN}"
        "${BANK_A_BIN}"
        "${BANK_B_BIN}"
        "${RECORDER_BIN}"
        "${DIAG_PARTICIPANT_ELF}"
)
