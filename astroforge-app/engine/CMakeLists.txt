# UNVERIFIED: CMake is not installed on the dev machine; the engine was built with g++ directly (docs/BUILD.md).
cmake_minimum_required(VERSION 3.20)
project(astroforge_engine CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
add_executable(astroforge-engine src/main.cpp)
add_executable(engine_tests tests/engine_tests.cpp)
enable_testing()
add_test(NAME engine_tests COMMAND engine_tests)
