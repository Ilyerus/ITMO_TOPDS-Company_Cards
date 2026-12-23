#pragma once

#include <map>
#include <set>
#include <string>
#include <vector>

struct Record {
    std::string name, domain, address, city;
    std::set<std::string> words;
};

using Pair = std::pair<size_t, size_t>;
struct Decision {
    std::string label, rationale;
};

std::set<std::string> keywords(const std::string& name);
std::map<Pair, std::string> candidates(const std::vector<Record>& cards);
Decision predict(const Record& a, const Record& b);
