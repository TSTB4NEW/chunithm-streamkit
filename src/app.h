// chunithm-streamkit — app.h
// 进程内单例：受互斥锁保护的全局快照 + 歌曲库 + 状态 JSON 构建。
#pragma once
#include <mutex>
#include <atomic>
#include <string>
#include <vector>
#include <unordered_map>
#include "state.h"
#include "songdb.h"
#include "profile.h"

namespace csk {

// 当前成绩归属的账号键（由 <data_dir>\account.txt 决定，空 = 本机不分账号）
std::string AccountKey();

class App {
public:
    static App& Get() { static App inst; return inst; }

    std::mutex mtx;
    Snapshot snap;
    SongDb db;
    Profile profile;
    std::string version = "0.1.0";
    std::string web_root;
    std::string config_path;
    std::string data_dir;          // 当前数据目录（/diag 展示用）
    // —— hook 安装结果：安装期写一次，之后只读；/diag 与叠层提示都靠它 ——
    bool hook_score = false;
    bool hook_combo = false;
    bool hook_song = false;
    bool hook_diff = false;
    bool hook_maxscore = false;
    bool hook_bestscore = false;
    bool hook_fastlate = false;
    bool demo = false;
    // —— 功能总闸（[feature] 段）——
    // 计分板：关闭后不装采集 hook、不做采样
    std::atomic<bool> scoreboard{true};
    // 直播互动：弹幕接收 / 点歌队列 / 小人律动 各自的页面总开关
    std::atomic<bool> feat_danmaku{true};
    std::atomic<bool> feat_songrequest{true};
    std::atomic<bool> feat_mascot{true};
    // FAST/LATE hook 单独开关：关掉只影响快慢统计，判定四数不受影响
    std::atomic<bool> feat_fastlate{true};
    // 点歌跳转：允许 /select 改写游戏内存里「当前选中曲目」（默认关，重开游戏生效）
    std::atomic<bool> feat_songjump{false};
    // 演示模式使用的临时歌曲表（与 db 同锁保护）
    std::unordered_map<uint32_t, SongInfo> demoSongs;

    // —— 点歌队列（独立于 snap，避免主采样循环每帧覆盖）——
    struct RequestNotice {
        std::string user;
        std::string query;
        std::string title;
        std::string status;
        std::string text;     // 叠加层直接显示的文案
        uint32_t t_ms = 0;
    };

    // 模糊匹配后等待观众选择
    struct RequestCandidate {
        uint32_t song_id = 0;
        std::string title;
        std::string artist;
        std::array<double, 6> consts{};
        std::string we_tag;
    };
    struct PendingSelection {
        bool active = false;
        unsigned uid = 0;
        std::string user;
        std::string query;
        int difficulty = -1;
        uint32_t t_ms = 0;
        std::vector<RequestCandidate> candidates;
    };

    std::atomic<bool> request_enabled{false};
    int request_max = 12;
    // 限流（默认全关，主播自行开）：uid==0 的手动/本地注入永远不受限
    int request_max_per_user = 0;    // 0=不限；每人同时排队首数
    int request_cooldown_s = 0;      // 0=不限；同一人两次点歌最小间隔（秒）
    std::unordered_map<unsigned, uint32_t> last_req_ms;   // uid → 上次成功点歌时刻
    unsigned owner_uid = 0;   // B站房主 UID（兼容老配置）
    // 多平台房主键："bili:123" / "twitch:login"（小写）
    std::vector<std::string> owner_uids;
    // 判断某条弹幕是否来自房主（plat = "bili"/"twitch"）
    bool IsOwner(const std::string& plat, const std::string& uid,
                 const std::string& user) const;
    std::string OwnerText() const;
    std::string request_path; // songrequest.tsv 路径
    uint64_t request_seq = 0;
    uint64_t request_file_mtime = 0;   // 队列文件上次读/写的时间戳（100ns），用来判断"外部改过没有"
    std::deque<SongRequest> requests;   // 受 mtx 保护
    RequestNotice request_last;
    PendingSelection pending;           // 受 mtx 保护

    // 最近弹幕（最多 5 条，叠加层下方显示）
    std::deque<DanmakuMsg> chat;        // 受 mtx 保护
    void AddDanmaku(const std::string& plat, const std::string& user,
                    const std::string& text);

    // 配置点歌开关与队列上限（启动时调用）
    void ConfigureRequests(bool enabled, int maxQueue, int maxPerUser = 0,
                           int cooldownSecs = 0);
    // 运行时开关点歌（不重启）；会取消待选择状态，但不删已有队列
    void SetRequestsEnabled(bool enabled);
    bool RequestsEnabled() const { return request_enabled.load(); }
    // 队列持久化：songrequest.tsv（数据目录）
    void SetQueuePath(const std::string& path);
    void LoadQueue();
    void MaybeReloadQueueFromFile();   // 文件被外部（启动器）改过就重载，2 秒节流
    // 收到一条点歌弹幕；返回状态字符串
    std::string AddSongRequest(const std::string& user, unsigned uid,
                               const std::string& query);
    // 随机点歌：按难度/定数/分类/版本筛选；无条件则全范围随机且不指定难度
    std::string AddRandomRequest(const std::string& user, unsigned uid,
                                 const std::string& args);
    // 观众回复数字完成选择；返回是否已消费该消息
    bool HandleSelection(unsigned uid, int number);
    // 定时清理超时的待选择状态
    void ExpireSelection();
    // 观众取消自己的点歌；返回移除数量
    int CancelRequestsByUser(unsigned uid, const std::string& user);
    // 房主按「序号 / 曲名」删歌；返回状态字符串
    std::string OwnerRemoveRequest(const std::string& arg);
    bool RemoveRequest(uint64_t id);
    bool MoveRequest(uint64_t id, int toIndex);
    bool MovePendingCandidate(int from, int to);
    bool RemovePendingCandidate(int index);
    bool ChoosePendingCandidate(int index);
    void ClearRequests();
    // 给叠加层显示一条提示（如权限不足）
    void SetNotice(const std::string& status, const std::string& text);
    // 调用处须持有 mtx
    void SaveQueueLocked();
    void SetNoticeLocked(const std::string& status, const std::string& text);
    void CancelPendingLocked();
    std::string QueueCandidateLocked(const RequestCandidate& c, const std::string& user,
                                     unsigned uid, const std::string& query, int diff,
                                     uint32_t t);
    std::string BuildPendingJsonLocked();
    // 游戏中开始某首歌时标记为「正在游玩」；回到选歌状态时调用 OnSongEnded 移除
    void OnSongStarted(uint32_t musicId);
    void OnSongEnded();

    // 构建 /state 返回的 JSON（内部自行加锁）
    std::string BuildStateJson(bool withFeed);
    std::string BuildEventJson(const JudgeEvent& ev);
    std::string BuildHealthJson();
  std::string BuildNetInfoJson();
    std::string BuildRequestsJson();
    std::string BuildChatJson();
    // 调用处须持有 mtx
    std::string BuildRequestsJsonLocked();
    std::string BuildChatJsonLocked();
};

} // namespace csk
