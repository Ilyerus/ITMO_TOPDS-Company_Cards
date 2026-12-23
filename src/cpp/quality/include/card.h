#ifndef CARD_H
#define CARD_H

#include <string>

class Card {
private:
    int id = 0;
    std::string name;
    std::string domain;
    std::string address;
    std::string city;
    std::string hours;
    std::string services;
    std::string url;
    std::string source;
    std::string collected_at;

public:
    Card() = default;

    Card(
        int id,
        const std::string& name,
        const std::string& domain,
        const std::string& address,
        const std::string& city,
        const std::string& hours,
        const std::string& services,
        const std::string& url,
        const std::string& source,
        const std::string& collected_at
    );

    int getId() const;
    const std::string& getName() const;
    const std::string& getDomain() const;
    const std::string& getAddress() const;
    const std::string& getCity() const;
    const std::string& getHours() const;
    const std::string& getServices() const;
    const std::string& getUrl() const;
    const std::string& getSource() const;
    const std::string& getCollectedAt() const;
};

#endif