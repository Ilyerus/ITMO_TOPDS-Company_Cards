#pragma once

#include <map>
#include <unordered_map>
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

class CandidateIndex {
    std::unordered_map<std::string, std::vector<size_t>> groups;
    std::unordered_map<std::string, size_t> citySizes;
    size_t count = 0;

public:
    std::map<size_t, std::string> append(const Record& card);
    const auto& buckets() const { return groups; }
};

std::set<std::string> keywords(const std::string& name);
std::map<Pair, std::string> candidates(const std::vector<Record>& cards);
Decision predict(const Record& a, const Record& b);
