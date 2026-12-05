#include <cstdio>
#include <string>
#include <vector>
#include <thread>
#include <atomic>
#include <mutex>

int main() {
    std::vector<int> v{1, 2, 3};
    std::atomic<int> a{0};
    std::mutex m;
    std::thread t([&]() {
        std::lock_guard<std::mutex> g(m);
        a.store(static_cast<int>(v.size()));
    });
    t.join();
    std::string s = "hello " + std::to_string(a.load());
    std::printf("%s\n", s.c_str());
    return 0;
}
