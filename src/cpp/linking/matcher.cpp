#include "matcher.hpp"
#include <algorithm>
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

// Уточнения помещения не входят в ключ здания, но могут исключить совпадение.
void Record::prepare() {
    words = keywords(name);
    static const regex details(" ((офис|помещение|этаж|вход|кабинет) [0-9]+|[0-9]+ (этаж|вход)).*$");
    building = regex_replace(address, details, "");
    detail = address.substr(building.size());
    if (building.starts_with("улица ")) building.erase(0, string("улица ").size());
    // Номер дома должен идти после названия улицы. Корпус сохраняется в ключе.
    static const regex number(
        R"(^(.+?) (([0-9]+)(?:[a-z]|\xD0[\xB0-\xBF]|\xD1[\x80-\x8F])?(?:[/-][0-9]+(?:[a-z]|\xD0[\xB0-\xBF]|\xD1[\x80-\x8F])?)*)(?: (?:корпус|строение) [0-9]+[^ ]*)*$)");
    smatch match;
    street.clear();
    house.clear();
    if (!regex_match(building, match, number)) return;
    static const set<string> types = {"проспект", "переулок", "проезд", "площадь", "бульвар", "шоссе"};
    if (types.contains(match[1].str()) || match[1].str().ends_with(" корпус")
        || match[1].str().ends_with(" строение")) return;
    street = match[1].str();
    house = match[3].str();
}

// Сначала ищем совпадения с уже добавленными карточками, затем сохраняем индекс.
map<size_t, string> CandidateIndex::append(const Record& c) {
    const size_t i = count++;
    const size_t citySize = c.city.empty() ? 0 : ++citySizes[c.city];
    // Для названий и слов берём 5% уже поступивших карточек города.
    // Нижняя граница нужна на старте, верхняя ограничивает крупные группы.
    const size_t nameLimit = clamp<size_t>(citySize / 20, 8, 32);
    map<size_t, string> matches;
    auto add = [&](const string& key, const string& reason, bool weak = false) {
        auto& group = groups[key];
        // Bound comparisons from common words/names without removing old links.
        // Domain and building matches are still checked independently.
        constexpr size_t weakLimit = 32;
        if (weak && group.size() >= weakLimit) {
            group.push_back(i);
            return;
        }
        for (size_t j : group) {
            if ((key.starts_with("w:") || key.starts_with("n:")) && group.size() >= nameLimit) {
                break;
            }
            auto& reasons = matches[j];
            if (!reasons.empty()) reasons += ", ";
            reasons += reason;
        }
        group.push_back(i);
    };
    if (!c.domain.empty()) add("d:" + c.domain, "домен");
    if (c.city.empty()) return matches;
    string prefix = c.city + "\t";
    if (!c.building.empty()) add("a:" + prefix + c.building, "город и адрес", c.house.empty());
    if (!c.name.empty()) add("n:" + prefix + c.name, "город и название", true);
    for (const auto& word : c.words) {
        if (word.find_first_not_of("0123456789") != string::npos)
            add("w:" + prefix + word, "слово " + word, true);
    }
    return matches;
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
    if (sameCity && !a.house.empty() && !b.house.empty()) {
        if (a.building == b.building) {
            if (!a.detail.empty() && !b.detail.empty() && a.detail != b.detail)
                return {"неясно", "различаются детали помещения"};
            if (name || (domain && shared))
                return {"та же точка", "совпадают адрес и название либо домен с частью названия"};
        }
        if (domain && name && (a.house != b.house ||
            (a.street == b.street && a.building != b.building)))
            return {"другой филиал той же сети", "общий домен и название, разные дома или корпуса"};
    }
    if (!domain && !shared && !a.words.empty() && !b.words.empty() &&
        !a.domain.empty() && !b.domain.empty())
        return {"разные организации", "разные домены и значимые слова"};
    return {"неясно", "мало данных или признаки противоречат друг другу"};
}
