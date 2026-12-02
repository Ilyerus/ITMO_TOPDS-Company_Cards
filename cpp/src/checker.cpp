#include "checker.hpp"
#include "validator.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <sstream>
#include <thread>

#ifdef ENABLE_HTTP_CHECK
#include <curl/curl.h>
#endif

namespace {

bool IsValidUtf8(std::string_view s) {
    size_t i = 0;
    while (i < s.size()) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        if (c < 0x80) {
            ++i;
        } else if ((c >> 5) == 0x6 && i + 1 < s.size() &&
                   (static_cast<unsigned char>(s[i + 1]) >> 6) == 0x2) {
            i += 2;
        } else if ((c >> 4) == 0xE && i + 2 < s.size() &&
                   (static_cast<unsigned char>(s[i + 1]) >> 6) == 0x2 &&
                   (static_cast<unsigned char>(s[i + 2]) >> 6) == 0x2) {
            i += 3;
        } else if ((c >> 3) == 0x1E && i + 3 < s.size() &&
                   (static_cast<unsigned char>(s[i + 1]) >> 6) == 0x2 &&
                   (static_cast<unsigned char>(s[i + 2]) >> 6) == 0x2 &&
                   (static_cast<unsigned char>(s[i + 3]) >> 6) == 0x2) {
            i += 4;
        } else {
            return false;
        }
    }
    return true;
}

std::string Cp1251ToUtf8(std::string_view raw) {
    std::string out;
    out.reserve(raw.size() * 2);
    for (unsigned char c : raw) {
        if (c < 0x80) {
            out.push_back(static_cast<char>(c));
        } else if (c == 0xA8) {
            out += "\xD0\x81";  // Ё
        } else if (c == 0xB8) {
            out += "\xD1\x91";  // ё
        } else if (c >= 0xC0 && c <= 0xDF) {
            out.push_back(static_cast<char>(0xD0));
            out.push_back(static_cast<char>(c - 0x30));  // А..Я
        } else if (c >= 0xE0 && c <= 0xEF) {
            out.push_back(static_cast<char>(0xD0));
            out.push_back(static_cast<char>(c - 0x30));  // а..п
        } else if (c >= 0xF0) {
            out.push_back(static_cast<char>(0xD1));
            out.push_back(static_cast<char>(c - 0x70));  // р..я
        } else {
            out.push_back(' ');
        }
    }
    return out;
}

std::string EnsureUtf8Html(const std::string& raw_html) {
    std::string head_sample = ToLowerUtf8(std::string_view(raw_html).substr(0, std::min<size_t>(2048, raw_html.size())));
    if (head_sample.find("windows-1251") != std::string::npos || !IsValidUtf8(raw_html)) {
        return Cp1251ToUtf8(raw_html);
    }
    return raw_html;
}

std::string ExtractHtmlTitle(const std::string& utf8_html) {
    std::string lower = ToLowerUtf8(utf8_html);
    size_t open_pos = lower.find("<title");
    if (open_pos == std::string::npos) return "";
    size_t tag_end = lower.find('>', open_pos);
    if (tag_end == std::string::npos) return "";
    size_t close_pos = lower.find("</title>", tag_end);
    if (close_pos == std::string::npos) return "";

    std::string raw_title = utf8_html.substr(tag_end + 1, close_pos - (tag_end + 1));
    std::string cleaned;
    cleaned.reserve(raw_title.size());
    bool prev_space = false;
    for (unsigned char c : raw_title) {
        if (c == '\r' || c == '\n' || c == '\t' || c == ' ') {
            if (!prev_space && !cleaned.empty()) {
                cleaned.push_back(' ');
                prev_space = true;
            }
        } else {
            cleaned.push_back(static_cast<char>(c));
            prev_space = false;
        }
    }
    while (!cleaned.empty() && cleaned.back() == ' ') cleaned.pop_back();
    return cleaned;
}

bool EvaluatePageContent(const std::string& utf8_html,
                         const std::string& title,
                         std::string_view expected_clinic_name,
                         std::string& verdict_out) {
    std::string lower_title = ToLowerUtf8(title);
    std::string sample = ToLowerUtf8(std::string_view(utf8_html).substr(0, std::min<size_t>(32768, utf8_html.size())));

    static const std::array<std::string_view, 8> kParkedMarkers = {
        "домен продается", "домен продаётся", "срок регистрации домена истек",
        "срок регистрации домена истёк", "domain is for sale", "страница не найдена",
        "404 not found", "ничего не найдено"
    };
    for (auto marker : kParkedMarkers) {
        if (lower_title.find(marker) != std::string::npos) {
            verdict_out = "PARKED_OR_404_PAGE";
            return false;
        }
    }

    static const std::array<std::string_view, 12> kDomainMarkers = {
        "стоматолог", "зуб", "клиник", "поликлиник", "имплант",
        "ортодонт", "протезир", "кариес", "dent", "smile", "stom", "2gis"
    };
    for (auto marker : kDomainMarkers) {
        if (sample.find(marker) != std::string::npos) {
            verdict_out = "RELEVANT_OK";
            return true;
        }
    }

    std::istringstream iss(ToLowerUtf8(expected_clinic_name));
    std::string token;
    while (iss >> token) {
        if (token.size() >= 6 && sample.find(token) != std::string::npos) {
            verdict_out = "RELEVANT_OK";
            return true;
        }
    }

    verdict_out = "IRRELEVANT_CONTENT";
    return false;
}

#ifdef ENABLE_HTTP_CHECK
size_t WriteCallback(char* ptr, size_t size, size_t nmemb, void* userdata) {
    size_t total = size * nmemb;
    auto* buffer = static_cast<std::string*>(userdata);
    if (buffer->size() < 131072) {
        size_t can_take = std::min(total, 131072 - buffer->size());
        buffer->append(ptr, can_take);
    }
    return total;
}
#endif

} 

HttpUrlChecker::HttpUrlChecker(long timeout_sec, int delay_ms)
    : timeout_sec_(timeout_sec), delay_ms_(delay_ms) {}

HttpProbeResult HttpUrlChecker::CheckUrl(std::string_view url, std::string_view expected_clinic_name) {
    std::string key(url);
    auto it = cache_.find(key);
    if (it != cache_.end()) {
        return it->second;
    }

    HttpProbeResult res;
    res.attempted = true;

#ifndef ENABLE_HTTP_CHECK
    res.verdict = "HTTP_DISABLED_AT_BUILD";
    cache_[key] = res;
    return res;
#else
    CURL* curl = curl_easy_init();
    if (!curl) {
        res.transport_error = "curl_easy_init failed";
        res.verdict = "NETWORK_ERROR";
        cache_[key] = res;
        return res;
    }

    std::string raw_body;
    curl_easy_setopt(curl, CURLOPT_URL, key.c_str());
    curl_easy_setopt(curl, CURLOPT_FOLLOWLOCATION, 1L);
    curl_easy_setopt(curl, CURLOPT_MAXREDIRS, 5L);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT, timeout_sec_);
    curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT, 6L);
    curl_easy_setopt(curl, CURLOPT_USERAGENT,
                     "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                     "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36");
    curl_easy_setopt(curl, CURLOPT_ACCEPT_ENCODING, "");
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, WriteCallback);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &raw_body);

    CURLcode code = curl_easy_perform(curl);
    if (code != CURLE_OK) {
        res.transport_error = curl_easy_strerror(code);
        res.verdict = "NETWORK_ERROR";
    } else {
        curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &res.http_code);
        char* eff_url = nullptr;
        curl_easy_getinfo(curl, CURLINFO_EFFECTIVE_URL, &eff_url);
        if (eff_url) res.effective_url = eff_url;

        std::string utf8_html = EnsureUtf8Html(raw_body);
        res.page_title = ExtractHtmlTitle(utf8_html);

        if (res.http_code >= 200 && res.http_code < 300) {
            res.is_reachable = true;
            res.content_relevant = EvaluatePageContent(utf8_html, res.page_title, expected_clinic_name, res.verdict);
        } else if (res.http_code == 403 && IsCatalogOrSocialHost(ExtractHostFromUrl(key))) {
            res.is_reachable = false;
            res.verdict = "CATALOG_ANTI_BOT_403";
        } else {
            res.is_reachable = false;
            res.verdict = "HTTP_ERROR";
        }
    }

    curl_easy_cleanup(curl);
    if (delay_ms_ > 0) {
        std::this_thread::sleep_for(std::chrono::milliseconds(delay_ms_));
    }

    cache_[key] = res;
    return res;
#endif
}