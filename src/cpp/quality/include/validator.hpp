#pragma once

#include "card.h"

#include <string>
#include <string_view>
#include <vector>

enum class CheckSeverity {
    Ok,
    Warn,
    Fail
};

struct RowAuditResult {
    Card card;
    CheckSeverity severity = CheckSeverity::Ok;
    std::vector<std::string> issues;

    std::string http_status = "SKIPPED";
    std::string effective_url;
    std::string page_title;
    std::string content_verdict = "NOT_CHECKED";
};

struct ColumnCompleteness {
    std::string column_name;
    size_t filled = 0;
    size_t missing = 0;
};

struct AuditSummary {
    size_t total_rows = 0;
    size_t ok_count = 0;
    size_t warn_count = 0;
    size_t fail_count = 0;
    size_t exact_duplicates = 0;
    std::vector<ColumnCompleteness> completeness;
};

std::string ToLowerUtf8(std::string_view input);
std::string ExtractHostFromUrl(std::string_view url);
bool IsCatalogOrSocialHost(std::string_view host);

std::vector<Card> LoadCsvRecords(
    const std::string& filepath,
    std::vector<std::string>& parse_errors
);

void ValidateRecordContours(RowAuditResult& audit);
AuditSummary BuildAuditSummary(const std::vector<RowAuditResult>& results);

bool SaveQualityReportCsv(
    const std::string& filepath,
    const std::vector<RowAuditResult>& results
);

bool SaveErrorsLogCsv(
    const std::string& filepath,
    const std::vector<RowAuditResult>& results
);