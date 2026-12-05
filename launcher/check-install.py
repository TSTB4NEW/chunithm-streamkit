#!/usr/bin/env python3
"""安装器端到端自检：拿一个假的游戏目录真装一遍，验完删干净。

    python launcher/check-install.py [--exe 路径]

和 check-launcher.py 的分工：那边只测 /api/plugin/install 的计划（dry run，不写盘），
这边真的复制文件、真的写 ini，覆盖「装对位置 / 幂等 / data_dir 指向启动器」。
不会碰真实游戏目录：每次都用一个临时目录 + 假的 chusanApp.exe。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

if os.name == "nt":
    try:
        os.system("chcp 65001 >nul")
    except Exception:
        pass
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(HERE, "bin", "Debug", "net6.0-windows", "ChunithmBililiveKit.Launcher.exe")
DIST = os.path.join(HERE, "dist", "ChunithmBililiveKit.Launcher.exe")
ASI = os.path.join(os.path.dirname(HERE), "build_zig", "chunithm_streamkit.asi")

passed, failed = 0, 0


def ok(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  [ok]   %s" % name)
    else:
        failed += 1
        print("  [FAIL] %s %s" % (name, detail))


def req(port, path, body=None, timeout=40):
    url = "http://127.0.0.1:%d%s" % (port, path)
    data = None if body is None else json.dumps(body).encode("utf-8")
    r = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"},
                               method="GET" if body is None else "POST")
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    exe = None
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == "--exe" and i + 1 < len(args):
            exe = args[i + 1]
    if not exe:
        exe = EXE if os.path.isfile(EXE) else DIST
    if not exe or not os.path.isfile(exe):
        print("[ERROR] 没找到启动器可执行文件，先跑 build-launcher.cmd")
        return 2
    if not os.path.isfile(ASI):
        print("[ERROR] 没有 %s，先跑 build_zig.cmd" % ASI)
        return 2

    exe_dir = os.path.dirname(exe)
    data = os.path.join(exe_dir, "data")
    port = 8971

    fake = os.path.join(tempfile.gettempdir(), "csk-install-test")
    shutil.rmtree(fake, ignore_errors=True)
    os.makedirs(fake, exist_ok=True)
    open(os.path.join(fake, "chusanApp.exe"), "wb").write(b"MZ")   # 只为过「目录选对了吗」这道门

    print("exe  %s" % exe)
    print("fake %s" % fake)
    proc = subprocess.Popen([exe, "--multi", "--dev", "--port=%d" % port],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(40):
            try:
                req(port, "/api/status", timeout=3)
                break
            except Exception:
                time.sleep(0.5)

        res = req(port, "/api/plugin/install", {"game_bin": fake, "dry_run": False})
        print("")
        print("== 首次安装 ==")
        ok("装完了", res.get("ok") is True, str(res.get("errors"))[:160])
        ok("有曲库缺失提示", any("music_db" in w for w in (res.get("warnings") or [])),
           str(res.get("warnings"))[:160])

        asi_dst = os.path.join(fake, "chunithm_streamkit.asi")
        cfg_dir = os.path.join(fake, "chunithm_streamkit")
        ini_dst = os.path.join(cfg_dir, "chunithm_streamkit.ini")
        ok("asi 落到 bin 根", os.path.isfile(asi_dst))
        ok("asi 和构建产物一样大", os.path.isfile(asi_dst) and os.path.getsize(asi_dst) == os.path.getsize(ASI))
        ok("cfg 子目录里没有 asi", not os.path.isfile(os.path.join(cfg_dir, "chunithm_streamkit.asi")))
        ok("ini 已生成", os.path.isfile(ini_dst))
        ok("web 进了 data", os.path.isfile(os.path.join(data, "web", "index.html")))
        ok("别名表进了 data", os.path.isfile(os.path.join(data, "music_alias.tsv")))
        if os.path.isfile(ini_dst):
            txt = open(ini_dst, encoding="utf-8-sig").read()
            line = [l for l in txt.splitlines() if l.startswith("data_dir=")]
            ok("ini 写了 data_dir", bool(line))
            ok("data_dir 指向启动器 data", bool(line) and line[0].split("=", 1)[1].strip() == data,
               line[0] if line else "")

        print("")
        print("== 二次安装（幂等）==")
        res2 = req(port, "/api/plugin/install", {"game_bin": fake, "dry_run": False})
        c2 = res2.get("counts") or {}
        ok("不再重复写文件", (c2.get("create") or 0) == 0 and (c2.get("replace") or 0) == 0, str(c2))
        ok("ini 被保留（不覆盖）", (c2.get("keep") or 0) >= 1, str(c2))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
        shutil.rmtree(fake, ignore_errors=True)
        shutil.rmtree(data, ignore_errors=True)

    print("")
    print("%d passed, %d failed" % (passed, failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
