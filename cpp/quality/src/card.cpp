#include "models/card.h"


Card::Card(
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
) {
    this->id = id;
    this->name = name;
    this->domain = domain;
    this->address = address;
    this->city = city;
    this->hours = hours;
    this->services = services;
    this->url = url;
    this->source = source;
    this->collected_at = collected_at;
}


int Card::getId() const {
    return id;
}


const std::string& Card::getName() const {
    return name;
}


const std::string& Card::getDomain() const {
    return domain;
}


const std::string& Card::getAddress() const {
    return address;
}


const std::string& Card::getCity() const {
    return city;
}


const std::string& Card::getHours() const {
    return hours;
}


const std::string& Card::getServices() const {
    return services;
}


const std::string& Card::getUrl() const {
    return url;
}


const std::string& Card::getSource() const {
    return source;
}


const std::string& Card::getCollectedAt() const {
    return collected_at;
}