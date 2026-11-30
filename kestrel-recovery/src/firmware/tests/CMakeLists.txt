cmake_minimum_required(VERSION 3.16)

project(kestrel_recovery_firmware_tests LANGUAGES C)

enable_testing()

add_executable(firmware_tests
    harness.c
    test_main.c
    ../diag/src/diag.c
    ../diag/src/diag_flash.c
    ../common/src/crc16.c
    ../common/src/crc32.c
    ../common/src/print.c
)

target_include_directories(firmware_tests PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}
    ../common/include
    ../diag/include
)
target_compile_definitions(firmware_tests PRIVATE DIAG_TESTING)
target_compile_features(firmware_tests PRIVATE c_std_11)
target_compile_options(firmware_tests PRIVATE
    -Wall -Wextra -Werror -Wconversion -Wsign-conversion -Wshadow
    -Wstrict-prototypes -Wmissing-prototypes
)

add_test(NAME firmware_tests COMMAND firmware_tests)
