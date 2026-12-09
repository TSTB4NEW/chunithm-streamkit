# Segatools 预设：模型与界面（2026-12-07 重写）

> 之前的问题：预设只是一层薄壳——列表只回键数、看不到内容、改内容得先应用再另存、
> 没有「当前用的是哪个」、删除/改名散在各处。这套已经整体换掉。

## 一句话模型

**一个预设 = 保存那一刻整份 `segatools.ini` 的快照。**

不是「补丁」、不是「差异列表」：快照意味着「切到这个预设 = 让 ini 变成这个样子」。
不在这份快照里的键（后来别的工具加进 ini 的）应用时**不会被删**，只是不归这个预设管。

## 四件事，四个动作

| 动作 | 写哪里 | 什么时候用 |
|---|---|---|
| **编辑**（保存修改） | 只写启动器里的预设 | 调参数，不想动游戏文件 |
| **应用**（应用到游戏） | 写 `segatools.ini`（先给差异 + `.bak`） | 真要生效 |
| **切换**（设为当前） | 只改「当前是谁」 | 标记这套是主力，不写文件 |
| **采集**（用当前 ini 覆盖 / 新建） | 用 ini 的内容覆盖预设 | 手改过 ini，把改动收回预设 |

这四件事以前挤在「保存为预设 / 应用 / 保存修改」三个按钮里，语义互相踩；
现在界面上各自独立，按钮文字就是它的副作用。

## 存储

```json
{
  "version": 2,
  "active": "Rin",
  "presets": {
    "Rin": {
      "name": "Rin", "note": "", "createdAt": "2026-12-07 13:21", "updatedAt": "...",
      "sections": { "vfs": { "amfs": "amfs" }, "chunii": { "path": "chunii-mux.dll" } }
    }
  }
}
```

- 位置：**启动器数据目录** `%LOCALAPPDATA%\ChunithmStreamkit\segatools.presets.json`
  （以前放游戏目录；游戏更新/换目录就丢，现在不会了）
- 旧格式 `{ "名字": {"段.键": "值"} }` 读取时自动迁移，迁移后仍可读旧文件（只读兜底）
- `.bak` 每次写前留一份

## 接口（`launcher/Server.cs` → `launcher/SegaPresets.cs`）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/segatools/presets` | 列表：`items[]`（段数/键数/时间/是否当前）+ `active` |
| GET | `/api/segatools/presets?name=Rin` | 详情：`sections` + 与 ini 的 `diff` |
| POST | `{action:"create"\|"save", name}` | 采集当前 ini 存成预设；同名要 `overwrite:true`，否则 409 |
| POST | `{action:"update", name, sections}` | 只改预设内容 |
| POST | `{action:"snapshot", name}` | 用当前 ini 覆盖预设 |
| POST | `{action:"rename"\|"duplicate"\|"delete", name, new}` | 改名 / 复制 / 删除 |
| POST | `{action:"activate", name}` | 设为当前（不写文件） |
| POST | `{action:"diff", name, sections?}` | 算差异（可用未保存的草稿比） |
| POST | `{action:"apply", name, sections?, confirm}` | 不带 confirm 回 409 + 完整差异；带 confirm 才写 ini |

`sections` 一律是 `{段: {键: 值}}`。旧客户端要的 `presets: {名字: 键数}` 仍然返回。

## 界面（`launcher/ui-shell/app.js` · `openSegatoolsModal`）

弹窗分两半，**动作按归属分开放，能少一个是一个**：

**左栏 = 预设自己的事**（改的是启动器里存的那份）
- 列表：名字 + 段/键数 + 「已应用」；最下面「不使用预设」= 直接改 ini
- 「新建」：把当前 ini 采集一份（同名会问「用当前 ini 覆盖」）
- 「保存修改」：全宽按钮，有未保存改动时变琥珀色并写「未保存」
- 三个小按钮：重命名 / 复制 / 删除

**右栏 = 看，以及应用**
- 顶部：名字 + 徽章（未保存 / 已是 ini 当前）+ «N 项和 ini 不一样»
- 节标签：每段一个，改过的段带黄点；ini 里有、预设里没有的段灰着显示（应用不会删它）
- 字段：黄底 = 和 ini 不一样；输入即改草稿，不发请求
- **右下角只有一个黄色大按钮「应用」**：写 segatools.ini
- 「看差异」已删：应用前的确认卡里直接列出 `键 · 旧值 → 新值`，不用先点一次

**确认卡统一走 `cskConfirm`**（和装插件、重建曲库同一套 `.cc-*` 视觉）：
标题 + 分段说明（会改哪个文件、改哪几项、出问题怎么回去、什么时候生效）+ 取消/主按钮。
安装、写 ini、还原备份、删除预设、同名覆盖、关窗警告全部用这一套，不再有裸 `window.confirm`。

卡片里只留一行摘要：`segatools.ini · N 段 · 预设：Rin`。

## 自检

`python launcher/check-launcher.py` 里新增 16 项，跑在 **ini 的临时副本**上：
建 → 同名 409 → 详情 → 改 ini → 差异 → 应用前 409 → 应用 → 值回滚 → 复制 → 改名 →
设为当前 → 列表 active → 删除 → active 清空，最后把 locate 指回原路径。

## 相关文件

- `launcher/SegaPresets.cs` 存储 + 动作（唯一实现）
- `launcher/Server.cs` `SegatoolsPresets` 只是薄薄一层 HTTP
- `launcher/ui-shell/app.js` 弹窗；`launcher/ui-shell/app.css` 末尾 `.sgm-*`
- `design/serve.py` 预览：同一套 v2 读法，写游戏文件一律拒绝（回 preview）