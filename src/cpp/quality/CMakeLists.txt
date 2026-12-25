option(ENABLE_HTTP_CHECK "Enable live HTTP verification via libcurl" ON)

add_executable(quality_audit
        src/card.cpp
        src/validator.cpp
        src/checker.cpp
        src/main.cpp
)

target_include_directories(quality_audit PRIVATE include)

if(APPLE)
    target_link_libraries(quality_audit PRIVATE icucore)
else()
    find_package(ICU REQUIRED COMPONENTS uc)
    target_link_libraries(quality_audit PRIVATE ICU::uc)
endif()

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
