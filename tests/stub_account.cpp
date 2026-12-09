// queue_test 只链接 app.cpp/hook.cpp，缺 main.cpp 里的 csk::AccountKey()。
// 这里给个空实现，让测试链路闭合（真实值只在 ASI 里用）。
#include <string>

namespace csk
{
    std::string AccountKey() { return ""; }
}
