#include "matcher.hpp"
#include <sstream>
#include <regex>
#include <unordered_map>

using namespace std;

set<string> keywords(const string& name) {
    static const set<string> common = {
        "стоматология", "стоматологическая", "стоматологический", "клиника", "поликлиника", "центр",
        "детская", "семейная", "стоматологии", "городская", "и", "на", "имени"
    };
    // В каталогах после названия часто добавляют улицу филиала.
    set<string> result;
    auto suffix = name.find(" на ");
    istringstream input(name.substr(0, suffix));
    string word, previous;
    while (input >> word) {
        if (previous == "центр" && word.find_first_not_of("0123456789") == string::npos)
            result.insert(previous + " " + word);
        else if (!common.contains(word))
            result.insert(word);
        previous = word;
    }
    return result;
}

map<Pair, string> candidates(const vector<Record>& cards) {
    unordered_map<string, vector<size_t>> groups;
    map<Pair, string> pairs;
    for (size_t i = 0; i < cards.size(); ++i) {
        const auto& c = cards[i];
        auto add = [&](const string& key, const string& reason) {
            auto& group = groups[key];
            for (size_t j : group) {
                auto& reasons = pairs[{j, i}];
                if (!reasons.empty()) reasons += ", ";
                reasons += reason;
            }
            group.push_back(i);
        };
        if (!c.domain.empty()) add("d:" + c.domain, "домен");
        if (c.city.empty()) continue;
        string prefix = c.city + "\t";
        if (!c.address.empty()) add("a:" + prefix + c.address, "город и адрес");
        if (!c.name.empty()) add("n:" + prefix + c.name, "город и название");
        for (const auto& word : c.words) {
            if (word.find_first_not_of("0123456789") != string::npos)
                add("w:" + prefix + word, "слово " + word);
        }
    }
    return pairs;
}

static string building(string address) {
    static const regex details(" (офис [0-9]+|[0-9]+ (этаж|вход)).*$");
    return regex_replace(address, details, "");
}

Decision predict(const Record& a, const Record& b) {
    bool domain = !a.domain.empty() && a.domain == b.domain;
    bool sameCity = !a.city.empty() && a.city == b.city;
    bool name = !a.words.empty() && (a.name == b.name || a.words == b.words);
    if (a.words.size() == 1 && a.words.begin()->find_first_not_of("0123456789") == string::npos)
        name = name && (domain || a.name.substr(0, a.name.find(" на ")) ==
                                   b.name.substr(0, b.name.find(" на ")));
    bool shared = false;
    for (const auto& word : a.words) {
        if (b.words.contains(word)) shared = true;
    }
    if (!a.address.empty() && !b.address.empty() && sameCity) {
        auto x = building(a.address), y = building(b.address);
        if (x == y && x.find_first_of("0123456789") != string::npos) {
            if (a.address != b.address && a.address != x && b.address != y)
                return {"неясно", "различаются детали помещения"};
            if (name || (domain && shared))
                return {"та же точка", "совпадают адрес и название либо домен с частью названия"};
        }
        static const regex house(" [0-9]+[^ ]*( (корпус|строение) [^ ]+)*$");
        if (domain && name && x != y && regex_search(x, house) && regex_search(y, house))
            return {"другой филиал той же сети", "общий домен и название, разные адреса"};
    }
    if (!domain && !shared && !a.words.empty() && !b.words.empty() &&
        !a.domain.empty() && !b.domain.empty())
        return {"разные организации", "разные домены и значимые слова"};
    return {"неясно", "мало данных или признаки противоречат друг другу"};
}
