#include "graph.hpp"
#include "matcher.hpp"

#include <chrono>
#include <iostream>
#include <sstream>
#include <sys/resource.h>

using namespace std;

static long peakKiB() {
    rusage usage{};
    if (getrusage(RUSAGE_SELF, &usage)) throw runtime_error("getrusage");
#ifdef __APPLE__
    return usage.ru_maxrss / 1024;
#else
    return usage.ru_maxrss;
#endif
}

struct Match {
    size_t left, right;
    char label;
};

static char classify(const Record& a, const Record& b) {
    const auto label = predict(a, b).label;
    if (label == "та же точка") return 'P';
    if (label == "другой филиал той же сети") return 'N';
    if (label == "разные организации") return 'D';
    return '?';
}

int main(int argc, char** argv) {
    size_t n;
    if (argc < 2 || !(cin >> n)) return 1;
    const string mode = argv[1];
    if (mode == "graph") {
        Graph graph(n);
        size_t a, b;
        while (cin >> a >> b) graph.connect(a, b);
        for (auto id : graph.components()) cout << id << ' ';
        return 0;
    }
    if (mode != "full" && mode != "index" && mode != "append") return 1;
    const size_t old = mode == "append" && argc == 3 ? stoull(argv[2]) : 0;
    if (old > n) return 1;
    string line;
    getline(cin, line);
    vector<Record> cards(n);
    for (auto& c : cards) {
        if (!getline(cin, line)) return 1;
        istringstream row(line);
        getline(row, c.name, '\t');
        getline(row, c.domain, '\t');
        getline(row, c.address, '\t');
        getline(row, c.city);
        c.words = keywords(c.name);
    }

    CandidateIndex index;
    vector<Match> matches;
    size_t comparisons = 0;
    auto append = [&](size_t i) {
        for (const auto& [j, reason] : index.append(cards[i])) {
            ++comparisons;
            matches.push_back({j, i, classify(cards[j], cards[i])});
        }
    };
    for (size_t i = 0; i < old; ++i) append(i);
    const size_t previous = comparisons;
    auto start = chrono::steady_clock::now();
    for (size_t i = old; i < n; ++i) {
        if (mode == "full") {
            for (size_t j = 0; j < i; ++j) {
                ++comparisons;
                char label = classify(cards[j], cards[i]);
                if (label == 'P' || label == 'N') matches.push_back({j, i, label});
            }
        } else {
            append(i);
        }
    }
    chrono::duration<double, milli> elapsed = chrono::steady_clock::now() - start;
    cout << comparisons - previous << '\t' << elapsed.count() << '\t' << peakKiB() << '\n';
    for (const auto& m : matches)
        cout << m.left << '\t' << m.right << '\t' << m.label << '\n';
    if (mode == "index") {
        for (const auto& [key, ids] : index.buckets())
            cout << "group\t" << ids.size() << '\t' << key << '\n';
    }
}
