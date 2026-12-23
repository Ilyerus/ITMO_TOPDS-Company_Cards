#include "graph.hpp"
#include "matcher.hpp"

#include <iostream>
#include <sstream>

using namespace std;

int main() {
    size_t count;
    if (!(cin >> count)) return 1;
    string line;
    getline(cin, line);
    vector<Record> cards(count);
    for (auto& card : cards) {
        if (!getline(cin, line)) return 1;
        istringstream row(line);
        getline(row, card.name, '\t');
        getline(row, card.domain, '\t');
        getline(row, card.address, '\t');
        getline(row, card.city);
        card.words = keywords(card.name);
    }
    Graph points(count);
    size_t a, b;
    while (cin >> a >> b) {
        if (a >= count || b >= count) return 1;
        points.connect(a, b);
    }
    for (auto id : points.components()) cout << id << ' ';
    cout << '\n';
    for (const auto& [pair, reason] : candidates(cards)) {
        auto [i, j] = pair;
        auto result = predict(cards[i], cards[j]);
        cout << i << '\t' << j << '\t' << reason << '\t'
             << result.label << '\t' << result.rationale << '\n';
    }
}
