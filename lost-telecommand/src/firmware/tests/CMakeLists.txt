cmake_minimum_required(VERSION 3.16)

project(lost_telecommand_firmware_tests LANGUAGES C)

enable_testing()

add_executable(firmware_tests
    harness.c
    test_main.c
    test_parser.c
    ../src/ltcp.c
    ../src/mission.c
    ../src/crc16.c
    ../src/session.c
)

target_include_directories(firmware_tests PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}
    ../include
)
target_compile_definitions(firmware_tests PRIVATE LTCP_TESTING)
target_compile_features(firmware_tests PRIVATE c_std_11)
target_compile_options(firmware_tests PRIVATE
    -Wall -Wextra -Werror -Wconversion -Wsign-conversion -Wshadow
    -Wstrict-prototypes -Wmissing-prototypes
)

add_test(NAME firmware_tests COMMAND firmware_tests)
