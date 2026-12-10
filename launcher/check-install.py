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


def nuke(path):
    """测试目录可能是目录联接/只读，shutil.rmtree 删不掉；用 rmdir /s /q 兜底。"""
    if not os.path.exists(path):
        return
    shutil.rmtree(path, ignore_errors=True)
    if os.path.exists(path):
        subprocess.run(["cmd", "/c", "rmdir", "/s", "/q", path], capture_output=True)
EXE = os.path.join(HERE, "bin", "Debug", "net6.0-windows", "ChunithmStreamkit.Launcher.exe")
DIST = os.path.join(HERE, "dist", "ChunithmStreamkit.Launcher.exe")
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
    """取 JSON。400/500 也要把 body 解出来 —— 安装失败的回执（errors / transaction）就在里面。"""
    url = "http://127.0.0.1:%d%s" % (port, path)
    data = None if body is None else json.dumps(body).encode("utf-8")
    r = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"},
                               method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8"))
        except Exception:
            body = {}
        body["_status"] = e.code
        return body
    except Exception as e:
        return {"ok": False, "error": str(e), "_status": 0}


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
    nuke(fake)
    os.makedirs(fake, exist_ok=True)
    open(os.path.join(fake, "chusanApp.exe"), "wb").write(b"MZ")   # 只为过「目录选对了吗」这道门

    print("exe  %s" % exe)
    print("fake %s" % fake)
    # headless：只起服务不建窗口（装了窗口版也测不到额外东西，只是吵）
    proc = subprocess.Popen([exe, "--multi", "--dev", "--headless", "--port=%d" % port],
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
        # 2.0.1 起 ini 在启动器自己的 data\plugin-cfg，游戏目录里不再有 chunithm_streamkit 目录
        cfg_dir = os.path.join(exe_dir, "data", "plugin-cfg")
        ini_dst = os.path.join(cfg_dir, "chunithm_streamkit.ini")
        ok("asi 落到 bin 根", os.path.isfile(asi_dst))
        ok("asi 和构建产物一样大", os.path.isfile(asi_dst) and os.path.getsize(asi_dst) == os.path.getsize(ASI))
        ok("cfg 子目录里没有 asi", not os.path.isfile(os.path.join(cfg_dir, "chunithm_streamkit.asi")))
        ok("游戏目录里没有 chunithm_streamkit 目录（只剩 asi）",
           not os.path.exists(os.path.join(fake, "chunithm_streamkit")))
        ok("ini 已生成", os.path.isfile(ini_dst))
        ok("web 进了 data", os.path.isfile(os.path.join(data, "web", "index.html")))
        ok("别名表进了 data", os.path.isfile(os.path.join(data, "music_alias.tsv")))
        if os.path.isfile(ini_dst):
            txt = open(ini_dst, encoding="utf-8-sig").read()
            line = [l for l in txt.splitlines() if l.startswith("data_dir=")]
            ok("ini 写了 data_dir", bool(line))
            ok("data_dir 指向启动器 data", bool(line) and line[0].split("=", 1)[1].strip() == data,
               line[0] if line else "")

        ledger = os.path.join(data, "install.json")
        ok("写了安装台账", os.path.isfile(ledger))
        if os.path.isfile(ledger):
            import hashlib
            led = json.load(open(ledger, encoding="utf-8"))
            ash = hashlib.sha256(open(ASI, "rb").read()).hexdigest()
            ok("台账记的是这份 asi 的哈希", led.get("asi_sha256") == ash, str(led.get("asi_sha256"))[:16])
            ok("台账带启动器版本", bool(led.get("launcher_version")), str(led.get("launcher_version")))

        doc = req(port, "/api/plugin/doctor")
        ok("doctor 带台账", isinstance(doc.get("installed"), dict), str(doc.get("installed"))[:80])
        ok("刚装完不算有新版本", doc.get("update_available") is False, str(doc.get("update_available")))

        print("")
        print("== 二次安装（幂等）==")
        res2 = req(port, "/api/plugin/install", {"game_bin": fake, "dry_run": False})
        c2 = res2.get("counts") or {}
        ok("不再重复写文件", (c2.get("create") or 0) == 0 and (c2.get("replace") or 0) == 0, str(c2))
        ok("ini 被保留（不覆盖）", (c2.get("keep") or 0) >= 1, str(c2))

        print("")
        print("== 卸载 ==")
        up = req(port, "/api/plugin/uninstall")
        ok("卸载计划出得来", up.get("dry_run") is True and up.get("ok") is True, str(up.get("errors")))
        ok("计划里有 asi", any(f.get("name") == "chunithm_streamkit.asi" and f.get("action") == "delete"
                               for f in up.get("files") or []), str(up.get("files"))[:160])
        ok("默认不动 ini", any("ini" in n for n in up.get("notes") or []), str(up.get("notes"))[:120])
        ok("卸载计划不写盘", os.path.isfile(os.path.join(fake, "chunithm_streamkit.asi")))

        un = req(port, "/api/plugin/uninstall", {"dry_run": False, "game_bin": fake})
        ok("卸载执行成功", un.get("ok") is True, str(un.get("errors"))[:120])
        ok("asi 已经从 bin 根没了", not os.path.isfile(os.path.join(fake, "chunithm_streamkit.asi")))
        ok("ini 还在", os.path.isfile(ini_dst))
        ok("数据目录还在", os.path.isdir(data))
        ok("台账跟着删了", not os.path.isfile(ledger))

        print("")
        print("== 卸载后重装 ==")
        ok("卸载默认不删数据目录", os.path.isdir(data))
        res3 = req(port, "/api/plugin/install", {"game_bin": fake, "dry_run": False})
        ok("重装成功", res3.get("ok") is True, str(res3.get("errors"))[:120])
        ok("asi 回来了", os.path.isfile(os.path.join(fake, "chunithm_streamkit.asi")))
        ok("重装不碰 ini", True if os.path.isfile(ini_dst) else False)

        print("")
        print("== 装到一半失败要回滚 ==")
        # 让「写 ini」这一步必然失败（把 ini 设成只读）：此时 web/ 已经挪到位了，
        # 事务必须把它们退回去，并清掉 staging。先把一个 web 文件改脏，逼它进 replace 列表。
        web_index = os.path.join(data, "web", "index.html")
        good_len = os.path.getsize(web_index)
        with open(web_index, "ab") as f:
            f.write(b"\n<!--tamper-->")
        import stat as _stat
        os.chmod(ini_dst, _stat.S_IREAD)
        try:
            resr = req(port, "/api/plugin/install", {"game_bin": fake, "dry_run": False})
        finally:
            os.chmod(ini_dst, _stat.S_IWRITE)
        tx = resr.get("transaction") or {}
        ok("失败被如实报出来", resr.get("ok") is False, str(resr.get("errors"))[:140])
        ok("事务标记已回滚", tx.get("rolled_back") is True, str(tx))
        ok("确实挪过文件才谈得上回滚", (tx.get("placed") or 0) >= 1, str(tx))
        ok("回滚把改脏的 web 文件还回来了", os.path.getsize(web_index) == good_len + len(b"\n<!--tamper-->"),
           "%s vs %s" % (os.path.getsize(web_index), good_len))
        stage_dir = os.path.join(data, ".staging")
        left = os.listdir(stage_dir) if os.path.isdir(stage_dir) else []
        ok("回滚后 staging 清掉了", not os.path.isdir(stage_dir),
           "tx=%s warnings=%s left=%s" % (tx, resr.get("warnings"), left))
        ok("asi 没被动过", os.path.isfile(os.path.join(fake, "chunithm_streamkit.asi")))

        print("")
        print("== 修好再装一次 ==")
        again = req(port, "/api/plugin/install", {"game_bin": fake, "dry_run": False})
        ok("重试成功", again.get("ok") is True, str(again.get("errors"))[:120])
        ok("web 文件回到发布包版本", os.path.getsize(web_index) == good_len,
           "%s vs %s" % (os.path.getsize(web_index), good_len))

        print("")
        print("== 连数据一起卸 ==")
        un2 = req(port, "/api/plugin/uninstall", {"dry_run": False, "game_bin": fake, "remove_data": True})
        ok("remove_data 生效", un2.get("ok") is True and not os.path.isdir(data), str(un2.get("errors"))[:120])
        ok("连数据卸时 ini 也一起没了（它就在 data 里）", not os.path.isfile(ini_dst))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
        nuke(fake)
        nuke(data)

    print("")
    print("%d passed, %d failed" % (passed, failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
