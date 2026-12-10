# 开发约定（给后续接手的人/AI）

> 2026-12-09 的本轮交接（备份搬家、配置目录联接、面板开关、**未解决的预览显示问题**）见
> `docs/HANDOFF-2026-12-09.md`；移动端 / 队列 / OBS 尺寸细节见 `docs/HANDOFF-mobile-chat.md`。

## 部署路径（**最容易出错的地方**）

```
bin\
└── chunithm_streamkit.asi        ← 游戏加载的是这份（bin 根目录，**游戏目录里唯一的文件**）
```

> **2.0.1 起不再建目录联接**：配置全部在 `<启动器>\data\plugin-cfg\`。插件按
> `%CSK_INI%`（启动器拉起游戏时注入）→ `%LOCALAPPDATA%\ChunithmStreamkit\plugin-cfg\` →
> `<bin>\chunithm_streamkit\ini`（老布局）→ `<bin>\chunithm_streamkit.ini`（更老）的顺序找 ini。
> `PluginConfigLink.Ensure()` 现在只负责把老布局的 ini/profiles 搬进启动器并删掉游戏侧那个目录。

> 联接由 `tools\move-plugin-cfg.ps1` 建立（`tools\revert-plugin-cfg.ps1` 可还原）。
> 插件按模块目录找配置，穿过联接读的是 `data\plugin-cfg`，所以游戏目录里零配置残留。
> 拷贝整个游戏目录时普通复制**不跟随**联接，要么连 `data\plugin-cfg` 一起搬，要么在新机器重跑脚本。
> web / cache / music_db 早已按 ini 的 `data_dir` 落在 `<启动器>\data\`，**不要再往游戏目录同步 web**。

- **ASI 必须复制到 `bin\chunithm_streamkit.asi`**，不是 `bin\chunithm_streamkit\` 里。
  加载器和 `27inchChuni.asi` / `music_level.asi` 一样，只扫 `bin\*.asi`。
- 数据目录里的同名 ASI 是历史误放的副本，从未被加载，不要再往里放。
- 部署统一走 `deploy.cmd`：默认**只铺 `chunithm_streamkit.asi`**；ini 由启动器首次启动从
  `plugin\*.ini.example` 生成（用户改过的不覆盖）。不要手写 cp 路径。
- ASI 被占用时报 `Device or resource busy`，说明游戏还开着 —— 等进程退出后再部署。

## 工具链：zig 在哪

这台机器的 zig 不在 PATH 里，放在：

```
..\chunithm-handviewer\grid\_tools\ziglang\ziglang\zig.exe
```

`build_zig.cmd` 和 `tests/run_tests.cmd` 已经内置这个回退路径（找不到 `zig` 时自动用它），
所以直接 `cmd /c build_zig.cmd` / `cmd /c tests\run_tests.cmd` 就行，不用再设 `ZIG`。
换机器/换目录时改这两处回退路径，或在环境里设 `ZIG`。

## 新增游戏数据：优先 inline hook

用户给 CE（Cheat Engine）截图要求「把某个值加进来」时，**默认走 inline hook**，
不要先想着用其它字段推算（推算依赖 `note_total` 之类的推断值，容易错）。

标准流程：

1. **确认指令**：CE 里那条指令的 RVA（`chusanApp.exe+0xXXXXXX`）和原始字节。
   注意 `chusanApp.exe` 是 **PE32（32 位）**，寄存器是 `eax/ecx`；
   CE 若显示 `rcx`，那是 64 位视图，按 32 位写。
2. **hook.h / hook.cpp**：
   - 加 `kXxxWriteRva`、`InstallXxx()`、`Xxx()`、`ResetXxx()`
   - `kOrigXxx[]` 存原始字节，`InstallAt()` 会校验，不匹配就记日志并放弃
   - stub 用 `pushal → 存寄存器 → popal → 重放原指令 → jmp *back`
3. **state.h**：`Snapshot` 加字段
4. **app.cpp**：`/state` JSON 加字段
5. **profile.h**：离开对局时 `hook::ResetXxx()`
6. **main.cpp**：按 ini 的 `xxx.hook` 安装并 `L().Info` 打日志
7. **ini**：加 `xxx.hook=1` 示例
8. **web**：优先用 hook 值，做范围校验，异常时回退到旧逻辑

验证顺序：`logs\csk_hook.log` 有没有 `xxx hook: ok` → `/state` 里字段是否正确 → 前端显示。

## 修改前端后的自查

改完必须自己截图看一遍（无头 Chrome + 静态服务器预览即可），确认：
布局没塌、没重叠、颜色符合预期，再向用户汇报。

## 启动器（launcher/，C# + WebView2）

- **界面不重写**：`design/*.html` + `design/*.css` 就是启动器界面，构建时拷成 `ui/`。
  想让窗口里多点什么，写 `launcher/ui-shell/app.css` / `app.js`，不要往设计稿里塞启动器代码。
- 后端接口在 `launcher/Server.cs`，契约与 `design/serve.py` 保持一致（照抄路径和字段），
  这样设计稿在浏览器预览和窗口里行为一致。
  `serve.py` 只做预览：只读接口回假数据（能读真 ini 就读真的），**写操作一律回 `preview:true` + 人话错误**，
  这样浏览器里点「安装」「保存」得到的是「只在启动器窗口里可用」，而不是 undefined / 404。
- **改了 .cs 之后先 `touch` 再构建**：自动化编辑工具常常保留原文件 mtime，MSBuild 会判定源码没变、直接跳过编译，
  于是 `launcher\dist\*.dll` 还是旧的（症状：新接口 404、新字段缺失、界面读到 undefined）。
  发布后核对 `launcher\dist\ChunithmStreamkit.Launcher.dll` 的修改时间是刚才。
- 改完必跑：`build-launcher.cmd debug` → `python launcher/check-launcher.py`（44 项）→
  `python launcher/check-ui.py`（26 项，3 场景）→ `--shot=D:\a.png` 看一眼渲染；`--js=gotoPage(N)` 可以先切页再截
  （`游戏设置` 是 `data-p=1`）。动了安装/卸载再跑 `python launcher/check-install.py`（29 项，用假游戏目录真装真卸）。
- **自检不许弹窗**：`--headless` 只起 HTTP 服务、不建窗口；`check-launcher.py` 与 `check-install.py` 默认就带它
  （要窗口版加 `--windowed`）。`check-ui.py` 必须真窗口（要做 DOM 审计），**只在用户要求时**跑。
- 打发布包：`pack.cmd` → `dist\ChunithmStreamkit-<版本>.zip`（自带 `plugin\`，解压即用）。
  **pack.cmd 必须 ASCII + CRLF**：cmd.exe 读 UTF-8 中文注释会散架，LF 也会让它把整段当一行。
- **改 UI 逻辑别靠截图判断**：先在 `check-ui.py` 里加断言再改。过去靠肉眼，同一个"开关真值和 ini
  不一致"的问题修了四遍才被审计脚本抓出根因（设计稿的 `__cskUiLoad()` 会覆盖）。
- 无边框窗口靠页面的 `.titlebar` 拖动，原生只实现 `WM_NCHITTEST` 和 postMessage 三个按钮。
- **不要**在 DPI 上偷懒：窗口尺寸要乘 `DeviceDpi/96`，再设 `ZoomFactor`；`AutoScaleMode` 保持 `None`。

## 其它

- 前端资源在 `web\`，改完用 `deploy.cmd web` 铺到 `<启动器>\data\web`（**不是游戏目录**）。
- 游戏没开时 `http://127.0.0.1:8770/` 不可用，可用
  `python -m http.server 8799 --directory web` 预览静态效果（拿不到封面和实时状态）。
