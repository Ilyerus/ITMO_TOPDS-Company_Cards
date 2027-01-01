#include "checker.hpp"
#include "validator.hpp"

#include <filesystem>
#include <iostream>

using namespace std;

int main(int argc, char** argv) {
    if (argc < 3 || argc > 4 || (argc == 4 && string_view(argv[3]) != "--http")) {
        cerr << "Usage: quality_audit <cards.csv> <report-directory> [--http]\n";
        return 2;
    }
#ifndef ENABLE_HTTP_CHECK
    if (argc == 4) {
        cerr << "HTTP checks are disabled in this build.\n";
        return 2;
    }
#endif

    try {
        vector<string> parse_errors;
        auto cards = LoadCsvRecords(argv[1], parse_errors);
        vector<RowAuditResult> results;
        results.reserve(cards.size());
        HttpUrlChecker checker;

        for (auto& card : cards) {
            RowAuditResult audit;
            audit.card = std::move(card);
            ValidateRecordContours(audit);
            const auto first = audit.card.getUrl().find_first_not_of(" \t\r\n");
            if (argc == 4 && first != string::npos) {
                const auto last = audit.card.getUrl().find_last_not_of(" \t\r\n");
                const auto url = string_view(audit.card.getUrl()).substr(first, last - first + 1);
                if (!ExtractHostFromUrl(url).empty()) {
                    auto probe = checker.CheckUrl(url, audit.card.getName());
                    if (probe.attempted) {
                        audit.http_status = probe.http_code == 0 ? "NO_RESPONSE" : to_string(probe.http_code);
                    }
                    for (long status : probe.retried_codes) {
                        audit.issues.push_back("Повтор после HTTP " + to_string(status));
                    }
                    if (probe.verdict != "RELEVANT_OK") {
                        audit.issues.push_back("Проверка URL: " + probe.verdict);
                    }
                    if (!audit.issues.empty() && audit.severity == CheckSeverity::Ok) {
                        audit.severity = CheckSeverity::Warn;
                    }
                    audit.effective_url = std::move(probe.effective_url);
                    audit.page_title = std::move(probe.page_title);
                    audit.content_verdict = std::move(probe.verdict);
                }
            }
            results.push_back(std::move(audit));
        }

        const auto summary = BuildAuditSummary(results);
        cout << "Проверено карточек: " << summary.total_rows << '\n';
        cout << "Без замечаний: " << summary.ok_count << '\n';
        cout << "С предупреждениями: " << summary.warn_count << '\n';
        cout << "С ошибками: " << summary.fail_count << '\n';
        cout << "Ошибок чтения CSV: " << parse_errors.size() << '\n';
        cout << "Точных дублей: " << summary.exact_duplicates << '\n';
        cout << '\n';
        for (const auto& column : summary.completeness) {
            cout << column.column_name << ": ";
            if (column.missing == 0) {
                cout << "всё ок\n";
            } else {
                cout << "отсутствуют (" << column.missing << ")\n";
            }
        }
        for (const auto& error : parse_errors) {
            cerr << error << '\n';
        }

        const filesystem::path directory(argv[2]);
        filesystem::create_directories(directory);
        const auto report = directory / "quality_report.csv";
        const auto errors = directory / "errors_log.csv";
        for (const auto& output : {report, errors}) {
            if (filesystem::exists(output) && filesystem::equivalent(output, argv[1])) {
                cerr << "Report would overwrite the input CSV.\n";
                return 2;
            }
        }
        if (!SaveQualityReportCsv(report.string(), results) ||
            !SaveErrorsLogCsv(errors.string(), results)) {
            cerr << "Cannot write reports to " << directory << '\n';
            return 2;
        }
        return summary.fail_count == 0 && parse_errors.empty() ? 0 : 1;
    } catch (const exception& error) {
        cerr << error.what() << '\n';
        return 2;
    }
}
