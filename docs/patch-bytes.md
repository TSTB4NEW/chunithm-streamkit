# 游戏本体补丁：字节对照表

> 来源：`launcher/PatchEngine.cs`（chuni_patch.py 的 C# 移植）。改的是 `chusanApp.exe` 的常量和指令字节，不碰存档。
> 找补丁：先按特征码扫，扫不到再按 **文件长度写死的偏移** 兜底。

## 四个补丁

| key | 名称 | 特征码（HEX） | 命中位置 | 原值 → 补丁值 | 含义 |
|---|---|---|---|---|---|
| `map` | 跳过跑图动画 | `8B 8E 84 00 00 00 6A 01 E8`（`mov ecx,[esi+0x84]; push 1; call`） | 特征 +7 | `6A 01` → `6A 00` | 传给「走地图」流程的 flag 1→0，直接跳过动画 |
| `tracks` | 曲数上限 3→6 | `B8 03 00 00 00 C3` + 最多 16 个 `CC` + `8B 44 24 04 53 B3 14` | 特征 +1，4 字节 | dword `3` → `N` | 一局曲数常量；N 由界面上的数字决定（1–99） |
| `clamp` | 解锁曲数钳制 | `B8 09 00 00 00 3B F0 5F 0F 47 F0 8B C6 5E 5D 5B 83 C4 08 C3` | 特征 +10（ModRM） | `F0` → `C0` | `cmovg esi,eax` → `cmovg eax,eax`（空操作），「最多 9 首」的钳制失效 |
| `total` | 跳过总分结算 | `C7 46 14 0D 00 00 00`（`mov dword [esi+0x14], 0x0D`） | 特征 +3，共 3 处 | `0D` → `0E` | 结算状态 13→14，绕过总分结算屏 |

`map` 还兼容已经打过的变体：`8B 8E 84 00 00 00 6A 00 E8`（`push 0`），命中位置同样 +7。

`total` 用 RVA 过滤，只认落在 `0x9F3000`–`0x9FF000` 的那几处（别误改别的 `mov [esi+0x14],0x0D`）。

## 按版本写死的偏移

| 文件长度 | map | tracks | clamp | total |
|---|---|---|---|---|
| `26064384` | `0x8D63DA` | `0x3EE331` | `0x6F8B82` | —（只能靠特征码） |
| `26306048` | `0x8FBCBA` | `0x3F1461` | `0x7108D2` | `0x9F4462` / `0x9FCFDC` / `0x9F609C` |

## 打补丁 / 取消 的规则

后端的 `Apply(sel, revert)`：

- `sel[key] = true` → 打上：
  - `map` / `clamp` / `total`：只在当前字节 == 原值时写补丁值（已经打过的点跳过，不重复计数）
  - `tracks`：写 dword N；当前值已经是 N 就不算一次改动
- `sel[key] = false` → **取消（还原该处原字节）**：
  - `map` → `01`，`clamp` → `F0`，`total` 每处 → `0D`（仅当当前 == 补丁值）
  - `tracks` → 写回 dword `3`
- `sel` 里没有这个 key → 保持现状（旧客户端的行为）
- 取消时如果当前字节既不是原值也不是补丁值（手改/版本变了），那一处跳过，不硬写

`revert = true`（「还原备份」）是另一件事：用整份 `chusanApp.exe.bak_chunipatch` 覆盖回去。

## 备份

- 路径：`<游戏 bin>\chusanApp.exe.bak_chunipatch`
- **只在第一次打补丁时创建**，之后不再覆盖
- 但它不一定是「游戏原版」：如果第一次打补丁之前 exe 里已经有补丁（手改、旧工具、或者补丁打完才第一次点应用），备份里就会带着补丁
- 状态接口会检查备份本身：`backup.original`（true 才是全原版）、`backup.patched_items`（备份里已含哪些补丁）
- 弹窗里的备份行和「还原备份」确认卡都会照这个结果显示警告；`original=false` 时文案是「还原=回到那份（含补丁），不是原版」
- 想拿到真正的原版：用一份没打过补丁的 `chusanApp.exe`（游戏更新/校验/重装之后再备份）

## 状态判定（界面上的 已打 / 未打 / 部分）

对每个补丁的所有命中点：

- 全部 == 补丁值 → `on`（已打）
- 全部 == 原值 → `off`（未打）
- 其它 → `mixed`（部分）
- 特征码和已知偏移都定位不到 → `missing`（不兼容）

## 自查（游戏关着时）

```powershell
$p='X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe'
$d=[IO.File]::ReadAllBytes($p); $d.Length
# 26306048 这版：
#   map   0x8FBCBA  期望 00（已打） / 01（未打）
#   tracks 0x3F1461  期望 06 00 00 00 / 03 00 00 00
#   clamp 0x7108D2  期望 C0 / F0
#   total 0x9F4462 0x9FCFDC 0x9F609C  期望 0E / 0D
($d[0x8FBCBA]).ToString('X2')
($d[0x3F1461..0x3F1464] | % { $_.ToString('X2') }) -join ' '
($d[0x7108D2]).ToString('X2')
($d[0x9F4462]).ToString('X2')
```

## 风险

- 必须先关游戏：文件被占用时写入会失败或留下半个文件
- 换版本（`chusanApp.exe` 长度变化）后，写死的偏移对不上；特征码也可能失配 → 用「重新定位」指到新的 exe，再点「补丁面板」看状态是否 `missing`
- 游戏更新/校验覆盖会把补丁冲掉，需要重打
