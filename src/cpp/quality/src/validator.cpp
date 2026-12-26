#include "validator.hpp"

#include <array>
#include <charconv>
#include <chrono>
#include <fstream>
#include <memory>
#include <set>
#include <stdexcept>
#include <unicode/uidna.h>

using namespace std;

namespace {

const array<string, 8> kolonki{
    "название", "собственный домен", "адрес точки", "город",
    "график", "услуги", "URL", "дата"
};

using Polya = array<string, 8>;

Polya PolyaKartochki(const Card& card) {
    return {
        card.getName(),
        card.getDomain(),
        card.getAddress(),
        card.getCity(),
        card.getHours(),
        card.getServices(),
        card.getUrl(),
        card.getCollectedAt()
    };
}

string Trim(string_view value) {
    const auto first = value.find_first_not_of(" \t\r\n");
    if (first == string_view::npos) {
        return {};
    }
    return string(value.substr(first, value.find_last_not_of(" \t\r\n") - first + 1));
}

bool ProchitatStroku(istream& input, vector<string>& fields, int& line, bool& malformed) {
    enum class State { Start, Bare, Quoted, Closed };
    State state = State::Start;
    fields.assign(1, {});
    malformed = false;
    bool consumed = false;

    for (int ch; (ch = input.get()) != EOF;) {
        consumed = true;
        if (ch == '\r' && input.peek() == '\n') {
            continue;
        }
        if (ch == '\n') {
            ++line;
            if (state != State::Quoted) {
                return true;
            }
        }
        if (state == State::Quoted) {
            if (ch == '"') {
                state = State::Closed;
            }
            else {
                fields.back() += static_cast<char>(ch);
            }
        } else if (ch == ',') {
            fields.emplace_back();
            state = State::Start;
        } else if (ch == '"' && state == State::Closed) {
            fields.back() += '"';
            state = State::Quoted;
        } else if (ch == '"' && state == State::Start) {
            state = State::Quoted;
        } else {
            if (ch == '"' || state == State::Closed) {
                malformed = true;
            }
            fields.back() += static_cast<char>(ch);
            state = State::Bare;
        }
    }
    malformed = malformed || state == State::Quoted;
    return consumed;
}

string AsciiDomain(string_view host) {
    if (host.empty() || host.size() > INT32_MAX) return {};
    static const auto idna = [] {
        UErrorCode status = U_ZERO_ERROR;
        unique_ptr<UIDNA, decltype(&uidna_close)> converter(
            uidna_openUTS46(UIDNA_USE_STD3_RULES | UIDNA_CHECK_BIDI | UIDNA_CHECK_CONTEXTJ,
                            &status), uidna_close);
        if (U_FAILURE(status)) throw runtime_error("ICU IDNA initialization failed");
        return converter;
    }();
    // DNS limits apply after conversion to ASCII, not to the original UTF-8 bytes.
    char ascii[255];
    UIDNAInfo info = UIDNA_INFO_INITIALIZER;
    UErrorCode status = U_ZERO_ERROR;
    const auto length = uidna_nameToASCII_UTF8(idna.get(), host.data(),
        static_cast<int32_t>(host.size()), ascii, sizeof(ascii), &info, &status);
    if (U_FAILURE(status) || info.errors || length <= 0) return {};
    string domain(ascii, length);
    if (domain.ends_with('.')) domain.pop_back();
    const auto dot = domain.rfind('.');
    if (domain.size() > 253 || dot == string::npos ||
        domain.find_first_not_of("0123456789", dot + 1) == string::npos) return {};
    return domain;
}

bool ValidDate(string_view date) {
    if (date.size() != 10 || date[4] != '-' || date[7] != '-') {
        return false;
    }
    auto read = [&](size_t offset, size_t count) {
        unsigned value = 0;
        const char* end = date.data() + offset + count;
        auto result = from_chars(date.data() + offset, end, value);
        return result.ec == errc{} && result.ptr == end ? value : 0U;
    };
    const unsigned year = read(0, 4);
    return year != 0 && chrono::year_month_day{
        chrono::year{static_cast<int>(year)}, chrono::month{read(5, 2)},
        chrono::day{read(8, 2)}}.ok();
}

void Issue(RowAuditResult& audit, CheckSeverity severity, string message) {
    if (severity > audit.severity) {
        audit.severity = severity;
    }
    audit.issues.push_back(std::move(message));
}

const char* SeverityName(CheckSeverity severity) {
    if (severity == CheckSeverity::Fail) {
        return "FAIL";
    }
    if (severity == CheckSeverity::Warn) {
        return "WARN";
    }
    return "OK";
}

void WriteCell(ostream& out, string_view cell) {
    out << '"';
    for (char ch : cell) {
        if (ch == '"') {
            out << '"';
        }
        out << ch;
    }
    out << '"';
}

bool SaveReport(const string& path, const vector<RowAuditResult>& results,
                bool issues_only) {
    ofstream out(path);
    out << "row,name,url,severity,issues,http_status,effective_url,page_title,content_verdict\n";
    for (const auto& audit : results) {
        if (issues_only && audit.issues.empty() && audit.content_verdict != "NETWORK_ERROR" &&
            audit.content_verdict != "HTTP_ERROR" && audit.content_verdict != "CATALOG_ANTI_BOT_403" &&
            audit.content_verdict != "IRRELEVANT_CONTENT" && audit.content_verdict != "PARKED_OR_404_PAGE") {
            continue;
        }
        string issues;
        for (const auto& issue : audit.issues) {
            if (!issues.empty()) {
                issues += ", ";
            }
            issues += issue;
        }
        out << audit.card.getId();
        for (string_view cell : array<string_view, 8>{
                 audit.card.getName(), audit.card.getUrl(), SeverityName(audit.severity), issues,
                 audit.http_status, audit.effective_url, audit.page_title, audit.content_verdict}) {
            out << ',';
            WriteCell(out, cell);
        }
        out << '\n';
    }
    out.close();
    return static_cast<bool>(out);
}

}  // namespace

string ToLowerUtf8(string_view input) {
    string result(input);
    for (size_t i = 0; i < result.size(); ++i) {
        auto ch = static_cast<unsigned char>(result[i]);
        if (ch >= 'A' && ch <= 'Z') {
            result[i] += 'a' - 'A';
        }
        if (ch != 0xD0 || i + 1 == result.size()) {
            continue;
        }
        auto next = static_cast<unsigned char>(result[i + 1]);
        if (next == 0x81) {
            result[i++] = static_cast<char>(0xD1);
            result[i] = static_cast<char>(0x91);
        } else if (next >= 0x90 && next <= 0xAF) {
            if (next >= 0xA0) {
                result[i] = static_cast<char>(0xD1);
            }
            result[++i] = static_cast<char>(next >= 0xA0 ? next - 0x20 : next + 0x20);
        }
    }
    return result;
}

string ExtractHostFromUrl(string_view url) {
    if (url.find_first_of(" \t\r\n\\") != string_view::npos) {
        return {};
    }
    const auto scheme_end = url.find("://");
    if (scheme_end == string_view::npos) {
        return {};
    }
    auto scheme = ToLowerUtf8(url.substr(0, scheme_end));
    if (scheme != "http" && scheme != "https") {
        return {};
    }
    url.remove_prefix(scheme_end + 3);
    auto host = url.substr(0, url.find_first_of("/?#"));
    const auto colon = host.find(':');
    if (colon != string_view::npos) {
        auto port = host.substr(colon + 1);
        unsigned value = 0;
        const auto result = from_chars(port.data(), port.data() + port.size(), value);
        if (result.ec != errc{} || result.ptr != port.data() + port.size() ||
            value == 0 || value > 65535) {
            return {};
        }
        host = host.substr(0, colon);
    }
    return AsciiDomain(host);
}

bool IsCatalogOrSocialHost(string_view host) {
    for (string_view domain : {"2gis.ru", "2gis.com", "yandex.ru", "yandex.com",
                                   "zoon.ru", "prodoctorov.ru", "napopravku.ru",
                                   "vk.com", "ok.ru", "t.me", "dzen.ru", "instagram.com"}) {
        if (host == domain || (host.ends_with(domain) && host.size() > domain.size() &&
                              host[host.size() - domain.size() - 1] == '.')) {
            return true;
        }
    }
    return false;
}

vector<Card> LoadCsvRecords(const string& filepath, vector<string>& parse_errors) {
    ifstream input(filepath, ios::binary);
    if (!input) {
        throw runtime_error("Cannot open CSV: " + filepath);
    }
    char bom[3]{};
    input.read(bom, 3);
    if (string_view(bom, 3) != "\xEF\xBB\xBF") {
        input.clear();
        input.seekg(0);
    }
    vector<string> fields;
    int line = 1;
    bool malformed = false;
    if (!ProchitatStroku(input, fields, line, malformed) || malformed || fields.size() != kolonki.size()) {
        throw runtime_error("Invalid CSV header");
    }
    for (size_t i = 0; i < fields.size(); ++i) {
        if (Trim(fields[i]) != kolonki[i]) {
            throw runtime_error("Unexpected CSV column: " + fields[i]);
        }
    }

    vector<Card> cards;
    int row = line;
    while (ProchitatStroku(input, fields, line, malformed)) {
        if (malformed || fields.size() != kolonki.size()) {
            if (malformed || fields.size() != 1 || !Trim(fields[0]).empty()) {
                parse_errors.push_back("Row " + to_string(row) + ": invalid CSV record");
            }
        } else {
            cards.emplace_back(
                row,
                fields[0],
                fields[1],
                fields[2],
                fields[3],
                fields[4],
                fields[5],
                fields[6],
                "",
                fields[7]
            );
        }
        row = line;
    }
    if (input.bad()) {
        throw runtime_error("Cannot read CSV: " + filepath);
    }
    return cards;
}

void ValidateRecordContours(RowAuditResult& audit) {
    const auto fields = PolyaKartochki(audit.card);
    for (size_t i = 0; i < fields.size(); ++i) {
        if (!Trim(fields[i]).empty()) {
            continue;
        }
        const bool required = i == 0 || i == 2 || i == 3 || i == 6 || i == 7;
        Issue(audit, required ? CheckSeverity::Fail : CheckSeverity::Warn,
              "Пропуск: " + string(kolonki[i]));
    }
    auto domain = Trim(audit.card.getDomain());
    const auto ascii = AsciiDomain(domain);
    if (!domain.empty() && (ascii.empty() || IsCatalogOrSocialHost(ascii))) {
        Issue(audit, CheckSeverity::Warn, "Некорректный собственный домен");
    }
    auto url = Trim(audit.card.getUrl());
    if (!url.empty() && ExtractHostFromUrl(url).empty()) {
        Issue(audit, CheckSeverity::Fail, "Некорректный URL");
    }
    auto date = Trim(audit.card.getCollectedAt());
    if (!date.empty() && !ValidDate(date)) {
        Issue(audit, CheckSeverity::Fail, "Некорректная дата");
    }
}

AuditSummary BuildAuditSummary(const vector<RowAuditResult>& results) {
    AuditSummary summary;
    summary.total_rows = results.size();
    for (const string& column : kolonki) {
        summary.completeness.push_back({column});
    }
    set<Polya> seen;
    for (const auto& audit : results) {
        if (audit.severity == CheckSeverity::Ok) {
            ++summary.ok_count;
        }
        else if (audit.severity == CheckSeverity::Warn) {
            ++summary.warn_count;
        }
        else {
            ++summary.fail_count;
        }

        auto fields = PolyaKartochki(audit.card);
        if (!seen.insert(fields).second) {
            ++summary.exact_duplicates;
        }
        for (size_t i = 0; i < fields.size(); ++i) {
            auto& column = summary.completeness[i];
            if (Trim(fields[i]).empty()) {
                ++column.missing;
            }
            else {
                ++column.filled;
            }
        }
    }
    return summary;
}

bool SaveQualityReportCsv(const string& filepath, const vector<RowAuditResult>& results) {
    return SaveReport(filepath, results, false);
}

bool SaveErrorsLogCsv(const string& filepath, const vector<RowAuditResult>& results) {
    return SaveReport(filepath, results, true);
}
