#!/usr/bin/env python3
"""界面自检：三个场景跑一遍 DOM 审计，断言「DOM 真值 == ini 真值」+ 锁定规则 + 点击行为。

    python launcher/check-ui.py [--exe 路径]

场景 A 原样；B 计分板关（下级必须锁、点了不许翻）；C 插件总闸关（下级全锁，但总闸还能点）。
改了 ini 会在结束时原样还原。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
AUDIT_JS = os.path.join(HERE, "tools", "ui-audit.js")
DEFAULT_EXES = [
    # 2.0.1 起配置在 <启动器>\data\plugin-cfg，只有 dist（部署目录）带 data；Debug 目录没有配置，审计会一直 ready:false
    os.path.join(HERE, "dist", "ChunithmStreamkit.Launcher.exe"),
    os.path.join(HERE, "bin", "Debug", "net6.0-windows", "ChunithmStreamkit.Launcher.exe"),
]
LOG = os.path.join(os.environ.get("LOCALAPPDATA", ""), "ChunithmStreamkit", "launcher.log")
GAME_BIN = os.environ.get("CSK_GAME_BIN", r"X:\Game\Chunithm\SDHD - MATE\bin")
# 2.0.1 起配置放在启动器自己的 data\plugin-cfg（游戏目录只剩 asi）
INI = os.path.join(HERE, "dist", "data", "plugin-cfg", "chunithm_streamkit.ini")

if os.name == "nt":
    try:
        os.system("chcp 65001 >nul")
    except Exception:
        pass
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

passed, failed = 0, 0


def ok(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  [ok]   %s" % name)
    else:
        failed += 1
        print("  [FAIL] %s %s" % (name, detail))


def read_lines(n=4000):
    try:
        with open(LOG, "r", encoding="utf-8", errors="replace") as f:
            return f.readlines()[-n:]
    except Exception:
        return []


def grab(tag, lines):
    pat = re.compile(r"ui: " + tag + r" (\{.*\})\s*$")
    for line in reversed(lines):
        m = pat.search(line)
        if m:
            try:
                return json.loads(m.group(1))
            except Exception:
                pass
    return None


def set_ini(key_section, key, value):
    """按段改一个键；键不存在就补到段末，段不存在就新建。"""
    with open(INI, "r", encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    cur, found, last = None, False, None
    for i, raw in enumerate(lines):
        s = raw.strip()
        if s.startswith("["):
            cur = s.strip("[]")
            continue
        if cur == key_section:
            if s.startswith(key + "="):
                lines[i] = key + "=" + value
                found = True
                break
            if s:
                last = i
    if not found:
        if last is not None:
            lines.insert(last + 1, key + "=" + value)
        else:
            lines += ["", "[" + key_section + "]", key + "=" + value]
    with open(INI, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def log_size():
    try:
        return os.path.getsize(LOG)
    except Exception:
        return 0


def lines_since(off):
    """从上次的字节位置往后读。

    两个坑都在这里踩过：
    1) 早先是"读最后 4000 行 + 前后长度差"，日志一超过 4000 行就永远只剩尾巴；
    2) 启动器会把超过 512 KB 的日志整份删掉重写（Log.Write 里的轮转），
       轮转后文件比 off 还短，seek(off) 直接落在文件尾 → 一个字都读不到，
       表现就是「明明跑了，脚本说没有 UI_AUDIT」。
    """
    try:
        size = os.path.getsize(LOG)
        with open(LOG, "rb") as f:
            if size < off:      # 轮转过了：读整份
                f.seek(0)
            else:
                f.seek(off)
            data = f.read()
        return data.decode("utf-8", "replace").splitlines()
    except Exception:
        return []


def run(exe, tag):
    """跑一次启动器，返回 (audit, probe, master)。"""
    off = log_size()
    shot = os.path.join(tempfile.gettempdir(), "csk-ui-%s.png" % tag)
    # 注：试过 --offscreen（挪屏幕外 / Opacity=0），Windows 会把这种窗口当不可见，
    # WebView2 立刻降频到页面脚本几乎不跑，审计必超时。要看 DOM 就只能真窗口。
    # --shotdelay 默认 1400ms：页面刚 navigated 就截图并关窗，而审计要等 ini 加载 + guard 注册，
    # 来不及上报就被关掉（表现：日志里一条 UI_AUDIT 都没有）。给到 8 秒。
    subprocess.run([exe, "--multi", "--port=8955", "--shotdelay=8000",
                    "--jsfile=" + AUDIT_JS, "--shotdelay=17000", "--shot=" + shot], timeout=180)
    lines = lines_since(off)
    if os.environ.get("CSK_UI_DEBUG"):
        sys.stderr.write("[dbg] tag=%s off=%s size=%s lines=%s audit=%s\n"
                         % (tag, off, log_size(), len(lines),
                            "yes" if grab("UI_AUDIT", lines) else "no"))

    return grab("UI_AUDIT", lines), grab("UI_PROBE", lines), grab("UI_MASTER", lines)


def check_scene(name, audit, probe, master, want_probe_blocked, want_master_clickable):
    print("== %s ==" % name)
    if audit is None:
        ok("%s 拿到审计结果" % name, False, "没有 UI_AUDIT（看 launcher.log 里这轮有没有 JS ERROR / UI_AUDIT）")
        return
    ok("ini 已加载", audit.get("ready") is True)

    maps = audit.get("mappings") or []
    missing = [m["sel"] for m in maps if m.get("dom") is None]
    ok("映射选择器都能找到", not missing, str(missing))
    bad = [m for m in maps if m.get("ok") is not True]
    ok("开关状态 == ini 真值", not bad,
       "; ".join("%s DOM=%s ini=%s" % (m["sel"], m["dom"], m["want"]) for m in bad))

    ind = audit.get("indicator")
    ok("标题栏有「必要配置」指示灯", isinstance(ind, dict) and bool(ind.get("text")), str(ind))
    if isinstance(ind, dict):
        # 必要配置四项：游戏目录 / 插件文件 / ASI loader / 曲库（「插件在跑」是使用态，不算安装项）
        ok("点开能列出各项配置", ind.get("items") == 3, str(ind))

    badl = [l for l in audit.get("locks") or [] if l.get("ok") is False]
    ok("锁定态符合规则", not badl,
       "; ".join("%s 期望=%s 实际=%s" % (l["sel"], l["expect"], l["actual"]) for l in badl))

    ok("failures 为空", not (audit.get("failures") or []), "; ".join(audit.get("failures") or []))

    if want_probe_blocked is None:
        pass
    elif probe and probe.get("skipped"):
        ok("有锁定项可测点击", False, "没有 .locked .sw（该场景本应存在）")
    elif probe:
        # 断言拦在「guard 挡下了这一次点击」上，而不是只看 class 有没有变：
        # 轮询里的 repaintFromIni 会在审计与点击之间重算锁定态，只看 class 会偶发假失败。
        # 只断言守卫真的把这次点击拦下来了。不再比对点击前后的 class：
        # 2s 轮询里的 repaintFromIni 会按 ini 重画锁定态，快照差和"点击是否生效"无关，
        # 拿它当断言会随机红（踩过三次）。before/after 只留在 detail 里方便看。
        ok("锁定项点击被拦下", (probe.get("blocked") or 0) >= 1,
           "%s blocked=%s allowed=%s before=%s after=%s" % (
               probe.get("sel"), probe.get("blocked"), probe.get("allowed"),
               probe.get("before"), probe.get("after")))
    else:
        ok("拿到点击探针", False, "no UI_PROBE")

    if master is None:
        ok("拿到总闸探针", False, "no UI_MASTER")
    elif not master.get("inLocked"):
        ok("总闸未被锁（无需探针）", True)
    else:
        # 只断言「总闸没被 lock 拦住」：它走 allowed 通道、这次点击没被记成 blocked。
        # class 是否当场翻过去取决于 ini 写入 + 后续 repaint 的时序，不作为断言条件。
        ok("总闸没被 lock 拦住", (master.get("allowed") or 0) >= 1 and (master.get("blocked") or 0) == 0,
           "allowed=%s blocked=%s before=%s after=%s" % (
               master.get("allowed"), master.get("blocked"),
               master.get("before"), master.get("after")))


def main():
    exe = None
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == "--exe" and i + 1 < len(args):
            exe = args[i + 1]
    if not exe:
        for c in DEFAULT_EXES:
            if os.path.isfile(c):
                exe = c
                break
    if not exe or not os.path.isfile(exe):
        print("[ERROR] 找不到启动器可执行文件，先跑 build-launcher.cmd")
        return 2
    if not os.path.isfile(AUDIT_JS):
        print("[ERROR] 缺少 launcher/tools/ui-audit.js")
        return 2
    if not os.path.isfile(INI):
        print("[ERROR] 找不到插件 ini：%s" % INI)
        return 2

    print("exe  %s" % exe)
    print("ini  %s" % INI)
    backup = INI + ".ui-check-backup"
    # 上一次要是被强杀（工具超时 / 关窗口），备份还在而 ini 停在 B、C 场景的临时值：
    # 先把残留备份盖回去再重新备份，别让自检把用户的 ini 留在「总闸关闭」。
    if os.path.isfile(backup):
        shutil.copy2(backup, INI)
        os.remove(backup)
        print("(上次自检没跑完，已按残留备份还原 ini)")
    shutil.copy2(INI, backup)
    try:
        print("")
        check_scene("A 默认状态", *run(exe, "a"), None, None)

        set_ini("feature", "scoreboard", "0")
        print("")
        check_scene("B 关掉计分板", *run(exe, "b"), True, None)

        set_ini("general", "enabled", "0")
        set_ini("feature", "scoreboard", "1")
        print("")
        check_scene("C 关掉插件总闸", *run(exe, "c"), True, True)
    finally:
        # 并行跑两份自检时，另一份可能已经把备份用掉了——别让还原步骤把自检打成异常
        if os.path.isfile(backup):
            shutil.copy2(backup, INI)
            os.remove(backup)
            print("\n(ini 已还原)")
        else:
            print("\n(备份已被另一份自检还原，跳过)")

    print("")
    print("%d passed, %d failed" % (passed, failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
