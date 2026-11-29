cmake_minimum_required(VERSION 3.16)
project(parallel_malware_features CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
# Same optimisation flags are used for the baseline and (later) the parallel builds.
set(CMAKE_CXX_FLAGS_RELEASE "-O3 -march=native")

find_package(PkgConfig REQUIRED)
pkg_check_modules(CAPSTONE REQUIRED capstone)

add_library(core STATIC src/core/reader.cpp src/core/extract.cpp)
target_include_directories(core PUBLIC src/core ${CAPSTONE_INCLUDE_DIRS})
target_link_directories(core PUBLIC ${CAPSTONE_LIBRARY_DIRS})
target_link_libraries(core PUBLIC ${CAPSTONE_LIBRARIES})

add_executable(seq src/seq/main.cpp)
target_link_libraries(seq PRIVATE core)
