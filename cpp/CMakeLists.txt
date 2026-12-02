cmake_minimum_required(VERSION 3.20)
project(data_quality_audit LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(ENABLE_HTTP_CHECK "Enable live HTTP verification via libcurl" ON)

add_executable(quality_audit
    src/validator.cpp
    src/checker.cpp
    src/main.cpp
)

target_include_directories(quality_audit PRIVATE include)

if(ENABLE_HTTP_CHECK)
    find_package(CURL REQUIRED)
    target_link_libraries(quality_audit PRIVATE CURL::libcurl)
    target_compile_definitions(quality_audit PRIVATE ENABLE_HTTP_CHECK)
endif()

if(MSVC)
    target_compile_options(quality_audit PRIVATE /W4 /utf-8)
else()
    target_compile_options(quality_audit PRIVATE -Wall -Wextra -Wpedantic)
endif()