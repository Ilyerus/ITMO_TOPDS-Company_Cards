cmake_minimum_required(VERSION 3.20)
project(company_cards LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_subdirectory(quality)
add_executable(link_cards linking/main.cpp linking/matcher.cpp)
add_executable(link_benchmark linking/benchmark.cpp linking/matcher.cpp)
