#pragma once

#include <string>
#include <string_view>
#include <unordered_map>

struct HttpProbeResult {
    bool attempted = false;
    long http_code = 0;
    std::string effective_url;
    std::string page_title;
    std::string transport_error;
    bool is_reachable = false;
    bool content_relevant = false;
    std::string verdict;  // 403, 404, netwotk error , http error, irr content
};

class HttpUrlChecker {
public:
    explicit HttpUrlChecker(long timeout_sec = 10, int delay_ms = 350);

    // Опрашивает url
    HttpProbeResult CheckUrl(std::string_view url, std::string_view expected_clinic_name);

private:
    long timeout_sec_;
    int delay_ms_;
    std::unordered_map<std::string, HttpProbeResult> cache_;
};