#!/usr/bin/env python3
"""启动器自检统一入口：默认只跑『和这次改动有关』的套件，发版才 --all。

    python launcher/check.py                # 按改动挑（没改东西就直接说"没变化"）
    python launcher/check.py --all          # 全部跑一遍
    python launcher/check.py --only dm,ui   # 指定套件
    python launcher/check.py --force        # 忽略改动记录，跑相关的全部
    python launcher/check.py --parallel     # 同时跑（快，但几个套件共用 ini/日志，
                                            #   只在你确认过隔离时用；默认串行）
    python launcher/check.py --verbose      # 打印子脚本完整输出

改完代码跑一次就好；单套件耗时约 5-20 秒，四套并行约 25 秒。
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STAMP = os.path.join(HERE, ".check-stamp")

# 套件 → 脚本
SUITES = {
    "launcher": "check-launcher.py",
    "ui": "check-ui.py",
    "previews": "check-previews.py",
    "dm": "check-dm.py",
}

# 套件关注哪些文件（改动这些就跑它）
WATCH = {
    "launcher": ["launcher/*.cs", "launcher/*.csproj"],
    "ui": ["launcher/ui-shell/*", "design/*"],
    "previews": ["web/*", "launcher/ui-shell/app.js"],
    "dm": ["launcher/Server.cs", "launcher/Program.cs", "launcher/MainForm.cs",
           "launcher/Danmaku/*", "launcher/ui-shell/app.js",
           "design/launcher.html", "web/chat.html"],
}

if os.name == "nt":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def newest_mtime(patterns):
    t = 0.0
    for pat in patterns:
        for p in glob.glob(os.path.join(ROOT, pat)):
            try:
                t = max(t, os.path.getmtime(p))
            except OSError:
                pass
    return t


def load_stamp():
    try:
        with open(STAMP, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_stamp(data):
    try:
        with open(STAMP, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception:
        pass


def parse(name, text):
    """"30 passed, 0 failed" 或 "全部预览交互正常（36 项）"。"""
    m = re.search(r"(\d+) passed,\s*(\d+) failed", text)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r"全部预览.*?（(\d+) 项）", text)
    if m:
        return int(m.group(1)), 0
    return 0, 1 if text.strip() else -1


def run_one(name, verbose):
    script = os.path.join(HERE, SUITES[name])
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    t0 = time.time()
    try:
        p = subprocess.run([sys.executable, script], capture_output=True, env=env)
        out = (p.stdout + p.stderr).decode("utf-8", "replace")
    except Exception as e:
        out = "跑不起来: %s" % e
    dt = time.time() - t0
    ok_n, bad_n = parse(name, out)
    if verbose or bad_n:
        print("----- %s" % name)
        print(out.rstrip())
    return {"name": name, "ok": ok_n, "bad": bad_n, "sec": dt, "out": out}


def main():
    args = sys.argv[1:]
    verbose = "--verbose" in args
    do_all = "--all" in args
    force = "--force" in args
    parallel = "--parallel" in args
    only = None
    for a in args:
        if a.startswith("--only="):
            only = [x.strip() for x in a.split("=", 1)[1].split(",") if x.strip()]

    stamp = load_stamp()
    pick = []
    for name in SUITES:
        if do_all or force:
            pick.append(name)
            continue
        if only is not None:
            if name in only:
                pick.append(name)
            continue
        last = stamp.get(name, 0)
        if newest_mtime(WATCH[name]) > last:
            pick.append(name)

    if only is not None:
        pick = [n for n in SUITES if n in only]

    if not pick:
        print("没有和上次自检相比的新改动 —— 想强制跑：--all 或 --force")
        return 0

    print("跑 %d 个套件：%s" % (len(pick), ", ".join(pick)))
    results = []
    if not parallel or len(pick) == 1:
        results = [run_one(n, verbose) for n in pick]
    else:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=len(pick)) as ex:
            results = list(ex.map(lambda n: run_one(n, verbose), pick))

    print()
    total_ok = total_bad = 0
    for r in results:
        total_ok += max(0, r["ok"])
        total_bad += max(0, r["bad"])
        mark = "ok  " if r["bad"] == 0 else "FAIL"
        print("  [%s] %-9s %3d 项 %5.1fs" % (mark, r["name"], r["ok"], r["sec"]))
        if r["bad"] == 0:
            stamp[r["name"]] = time.time()

    save_stamp(stamp)
    print("\n合计 %d 项 · 失败 %d 项" % (total_ok, total_bad))
    return 0 if total_bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
