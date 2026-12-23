#pragma once

#include <cstddef>
#include <queue>
#include <vector>

class Graph {
    std::vector<std::vector<size_t>> edges;

public:
    explicit Graph(size_t n) : edges(n) {}

    void connect(size_t a, size_t b) {
        edges.at(a).push_back(b);
        edges.at(b).push_back(a);
    }

    struct Step {
        size_t root, current;
        std::vector<size_t> discovered;
    };

    std::vector<size_t> components(std::vector<Step>* trace = nullptr) const {
        std::vector<size_t> group(edges.size(), edges.size());
        std::queue<size_t> queue;
        for (size_t start = 0; start < edges.size(); ++start) {
            if (group[start] != edges.size()) continue;
            group[start] = start;
            queue.push(start);
            while (!queue.empty()) {
                size_t v = queue.front();
                queue.pop();
                if (trace) trace->push_back({start, v, {}});
                for (size_t u : edges[v]) {
                    if (group[u] != edges.size()) continue;
                    group[u] = start;
                    queue.push(u);
                    if (trace) trace->back().discovered.push_back(u);
                }
            }
        }
        return group;
    }
};
