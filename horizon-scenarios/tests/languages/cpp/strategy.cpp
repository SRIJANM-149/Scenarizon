// Top 5 by 20-day momentum, 0.2 each, monthly.
#include <algorithm>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>

int main(int argc, char** argv) {
    std::string data, out;
    for (int i = 1; i + 1 < argc; i += 2) (std::string(argv[i]) == "--data" ? data : out) = argv[i + 1];

    std::ifstream in(data);
    std::string line;
    std::getline(in, line);
    std::set<std::string> seen;
    std::map<std::string, std::vector<double>> closes;
    while (std::getline(in, line)) {
        std::stringstream row(line);
        std::vector<std::string> f;
        for (std::string field; std::getline(row, field, ',');) f.push_back(field);
        seen.insert(f[0]);
        closes[f[1]].push_back(std::stod(f[5]));
    }
    std::vector<std::string> dates(seen.begin(), seen.end());

    std::ofstream file(out);
    file << "date,ticker,weight\n";
    for (size_t i = 20; i < dates.size(); ++i) {
        if (dates[i].substr(0, 7) == dates[i - 1].substr(0, 7)) continue;
        std::vector<std::pair<double, std::string>> rank;
        for (auto& [ticker, c] : closes) rank.push_back({-c[i] / c[i - 20], ticker});
        std::sort(rank.begin(), rank.end());
        for (size_t k = 0; k < 5; ++k) file << dates[i] << ',' << rank[k].second << ",0.2\n";
    }
    return file.good() ? 0 : 1;
}
