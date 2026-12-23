#include "graph.hpp"
#include "matcher.hpp"

#include <iostream>
#include <sstream>

using namespace std;

int main(int argc, char** argv) {
    const bool trace = argc == 2 && string(argv[1]) == "--trace";
    if (argc > 1 && !trace) return 1;
    size_t count;
    if (!(cin >> count)) return 1;
    string line;
    getline(cin, line);
    vector<Record> cards(count);
    if (!trace) for (auto& card : cards) {
        if (!getline(cin, line)) return 1;
        istringstream row(line);
        getline(row, card.name, '\t');
        getline(row, card.domain, '\t');
        getline(row, card.address, '\t');
        getline(row, card.city);
        card.prepare();
    }
    Graph points(count);
    size_t a, b;
    while (cin >> a >> b) {
        if (a >= count || b >= count) return 1;
        points.connect(a, b);
    }
    if (trace) {
        vector<Graph::Step> steps;
        points.components(&steps);
        for (const auto& step : steps) {
            cout << step.root << ' ' << step.current;
            for (auto id : step.discovered) cout << ' ' << id;
            cout << '\n';
        }
        return 0;
    }
    for (auto id : points.components()) cout << id << ' ';
    cout << '\n';
    CandidateIndex index;
    for (size_t j = 0; j < cards.size(); ++j) {
        for (const auto& [i, reason] : index.append(cards[j])) {
            auto result = predict(cards[i], cards[j]);
            cout << i << '\t' << j << '\t' << reason << '\t'
                 << result.label << '\t' << result.rationale << '\n';
        }
    }
}
