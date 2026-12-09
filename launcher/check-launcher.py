#!/usr/bin/env python3
"""launcher 冒烟检查：起一次启动器，逐条断言接口与渲染。

    python launcher/check-launcher.py [--port 8899] [--exe 路径]

不需要游戏在跑；不点「启动游戏」（那条会真的拉起 chusanApp.exe）。
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

# cmd 窗口默认 GBK，中文断言名会乱码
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
DEFAULT_EXES = [
    os.path.join(HERE, "dist", "ChunithmStreamkit.Launcher.exe"),
    os.path.join(HERE, "bin", "Debug", "net6.0-windows", "ChunithmStreamkit.Launcher.exe"),
]

passed, failed = 0, 0
HAS_DIR = True   # 没有游戏目录时（--fresh 全新用户），依赖目录的断言改成 SKIP，不算失败


def ok(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  [ok]   %s" % name)
    else:
        failed += 1
        print("  [FAIL] %s %s" % (name, detail))


def okd(name, cond, detail=""):
    """依赖游戏目录的断言：目录都没有的时候是「没东西可测」，明确 SKIP，不报红。"""
    if not HAS_DIR:
        print("  [skip] %s（没有游戏目录，fresh 的预期状态）" % name)
        return
    ok(name, cond, detail)


def get(port, path, timeout=3.0):
    """取 JSON；HTTP 错误返回带 _status 的对象，让断言自己报，不炸栈。"""
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"_status": e.code, "_body": e.read().decode("utf-8", "replace")[:200]}
    except Exception as e:
        return {"_error": str(e)}


def post(port, path, body=None, timeout=5.0):
    data = json.dumps(body or {}).encode("utf-8")
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), data=data,
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.getcode(), json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:
            return e.code, {"error": "non-json response"}
    except Exception as e:
        return 0, {"error": str(e)}


def free_port():
    """拿一个当前空闲的本地端口，避免和 serve.py / 另一个启动器抢 8899。"""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def main():
    port = None
    exe = None
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == "--port" and i + 1 < len(args):
            port = int(args[i + 1])
        if a == "--exe" and i + 1 < len(args):
            exe = args[i + 1]
    if port is None:
        port = free_port()
    if not exe:
        for c in DEFAULT_EXES:
            if os.path.isfile(c):
                exe = c
                break
    if not exe or not os.path.isfile(exe):
        print("[ERROR] 没找到启动器可执行文件，先跑 build-launcher.cmd")
        return 2

    fresh = "--fresh" in args
    state_dir = os.path.join(os.environ.get("LOCALAPPDATA", ""), "ChunithmStreamkit")
    state_before = os.path.getmtime(state_dir) if os.path.isdir(state_dir) else None

    print("exe  %s%s" % (exe, "   [--fresh 测试模式]" if fresh else ""))
    # --multi：并行跑多个套件时别被单实例锁挡掉
    cmd = [exe, "--multi", "--dev", "--port=%d" % port]
    # 默认 headless：自检不该在别人屏幕上开开关关。要看窗口就传 --windowed
    if "--windowed" not in args:
        cmd.append("--headless")
    if fresh:
        cmd.append("--fresh")
    proc = subprocess.Popen(cmd)
    try:
        deadline = time.time() + 25
        status = None
        while time.time() < deadline:
            probe = get(port, "/api/status", 1.0)
            if probe.get("ok") is True:
                status = probe
                break
            time.sleep(0.5)

        print("== 接口 ==")
        ok("/api/status 起来了", status is not None)
        if status:
            ok("status.ok", status.get("ok") is True)
            global HAS_DIR
            HAS_DIR = bool(status.get("game_bin"))
            okd("有 game_bin", HAS_DIR)
            ok("有 exe 字段", "exe" in status)
            ok("/api/status 带版本对账字段",
               bool(status.get("launcher_version")) and ("plugin_expected" in status)
               and ("plugin_version" in status) and ("version_mismatch" in status),
               "launcher_version / plugin_expected / plugin_version / version_mismatch")
            ok("/api/status 带启动器版本", bool(status.get("version")) and
               len((status.get("version") or "").split(".")) >= 2, str(status.get("version")))
            okd("status 带旧配置探测字段", "legacy_state" in status)
            code, mig = post(port, "/api/state/migrate", {})
            okd("迁移接口要么搬成功、要么明确说没有旧配置",
               (mig.get("ok") is True) or ("没有" in str(mig.get("error"))), "%s %s" % (code, mig.get("error")))
            if fresh:
                ok("fresh 标记为真", status.get("fresh") is True, str(status.get("fresh")))
                # 全新用户：没选过目录就是没有目录，不许自动猜默认路径
                ok("fresh 模式不猜游戏目录", not status.get("game_bin"),
                   "game_bin=[%s]" % status.get("game_bin"))
                _dm = get(port, "/api/dm/status")
                ok("fresh 模式下不算已登录 B 站",
                   not ((_dm.get("bili") or {}).get("logged_in")), json.dumps(_dm.get("bili"), ensure_ascii=False)[:90])
                state_after = os.path.getmtime(state_dir) if os.path.isdir(state_dir) else None
                ok("真状态目录没被写过", state_before == state_after, "%s -> %s" % (state_before, state_after))

        seg = get(port, "/api/segatools")
        okd("/api/segatools ok 或 need_locate",
           seg.get("ok") is True or seg.get("need_locate") is True,
           json.dumps(seg, ensure_ascii=False)[:120])
        if seg.get("ok"):
            ok("segatools 有 sections", isinstance(seg.get("sections"), list) and len(seg["sections"]) > 0)
            ok("每个 section 都有 keys", all("keys" in s for s in seg["sections"]))
            ok("解析到 path", bool(seg.get("path")))

        pat = get(port, "/api/patch")
        okd("/api/patch 不报错", "error" not in pat or pat.get("need_locate") is True,
           json.dumps(pat, ensure_ascii=False)[:140])

        disp = get(port, "/api/display")
        okd("/api/display ok", disp.get("ok") is True)
        okd("display.current 有宽高", bool((disp.get("current") or {}).get("width")))

        sess = get(port, "/api/session")
        okd("/api/session ok", sess.get("ok") is True)
        ok("session 有 token", len(sess.get("token") or "") >= 8)
        ok("session 有配对 url", "/pair?k=" in (sess.get("url") or ""))
        ip = sess.get("ip") or ""
        ok("推荐 IP 不是代理 TUN", not ip.startswith("198.18.") and not ip.startswith("198.19."), ip)

        pre = get(port, "/api/segatools/presets")
        okd("/api/segatools/presets ok", pre.get("ok") is True)
        ok("预设列表带 items / active",
           isinstance(pre.get("items"), list) and "active" in pre,
           json.dumps(pre, ensure_ascii=False)[:140])

        # ---- 预设生命周期：建 → 改 → 看差异 → 应用 → 切换 ----
        # 全部在 ini 的临时副本上做，跑完把 locate 指回原路径；不碰游戏目录。
        ini_path = seg.get("path") if seg.get("ok") else ""
        if HAS_DIR and ini_path and os.path.isfile(ini_path):
            import shutil
            import tempfile
            tmpdir = tempfile.mkdtemp(prefix="csk-preset-")
            tmpini = os.path.join(tmpdir, "segatools.ini")
            shutil.copy(ini_path, tmpini)
            na, nb = "__selftest_a", "__selftest_b"
            nc = nb + "x"
            # active 是全库共享的一个指针：测试会 activate 再 delete，跑完必须指回用户原来那个
            prev_active = (pre.get("active") or "").strip()
            try:
                _c, d = post(port, "/api/segatools/locate", {"path": tmpini})
                ok("预设：切到临时 ini", d.get("ok") is True, str(_c))
                for n in (na, nb, nc):
                    post(port, "/api/segatools/presets", {"action": "delete", "name": n})

                _c, d = post(port, "/api/segatools/presets", {"action": "create", "name": na})
                ok("预设：新建（采集当前 ini）",
                   d.get("ok") is True and d.get("keys", 0) > 0,
                   json.dumps(d, ensure_ascii=False)[:160])

                _c, d = post(port, "/api/segatools/presets", {"action": "create", "name": na})
                ok("预设：同名新建要 409", _c == 409 and bool(d.get("error")), "code=%s" % _c)

                full = get(port, "/api/segatools/presets?name=" + na)
                ok("预设：详情带 sections 与 diff",
                   full.get("ok") is True and isinstance(full.get("sections"), dict)
                   and isinstance(full.get("diff"), dict),
                   json.dumps(full, ensure_ascii=False)[:160])

                sections = full.get("sections") or {}
                sec0 = next(iter(sections), "")
                key0 = next(iter(sections.get(sec0) or {}), "")
                if sec0 and key0:
                    old = (sections.get(sec0) or {}).get(key0, "")
                    val = "1" if str(old) == "0" else "0"
                    _c, d = post(port, "/api/segatools", {"changes": {sec0 + "." + key0: val}, "confirm": True})
                    ok("预设：先改 ini 一项", d.get("ok") is True, json.dumps(d, ensure_ascii=False)[:120])

                    _c, dd = post(port, "/api/segatools/presets", {"action": "diff", "name": na})
                    ok("预设：差异算得出来",
                       dd.get("changed", 0) + dd.get("added", 0) >= 1,
                       json.dumps(dd, ensure_ascii=False)[:160])

                    _c, d = post(port, "/api/segatools/presets", {"action": "apply", "name": na})
                    ok("预设：应用前要确认（409 + 差异）",
                       _c == 409 and isinstance((d.get("diff") or {}).get("items"), list),
                       "code=%s" % _c)

                    _c, d = post(port, "/api/segatools/presets",
                                 {"action": "apply", "name": na, "confirm": True})
                    ok("预设：应用写回 ini",
                       d.get("ok") is True and d.get("count", 0) >= 1,
                       json.dumps(d, ensure_ascii=False)[:160])

                    after = get(port, "/api/segatools")
                    vals = {}
                    for s in after.get("sections", []):
                        for k in s.get("keys", []):
                            vals[s.get("name") + "." + k.get("key")] = k.get("value")
                    ok("预设：应用后值回到预设里的值",
                       vals.get(sec0 + "." + key0) == old,
                       "%r != %r" % (vals.get(sec0 + "." + key0), old))

                _c, d = post(port, "/api/segatools/presets", {"action": "duplicate", "name": na, "new": nb})
                ok("预设：复制", d.get("ok") is True, json.dumps(d, ensure_ascii=False)[:120])
                _c, d = post(port, "/api/segatools/presets", {"action": "rename", "name": nb, "new": nc})
                ok("预设：改名", d.get("ok") is True, json.dumps(d, ensure_ascii=False)[:120])
                _c, d = post(port, "/api/segatools/presets", {"action": "activate", "name": na})
                ok("预设：设为当前（不写文件）", d.get("ok") is True and d.get("active") == na)
                lst = get(port, "/api/segatools/presets")
                ok("预设：列表反映 active",
                   lst.get("active") == na
                   and any(i.get("name") == na and i.get("active") for i in lst.get("items", [])))
                _c, d = post(port, "/api/segatools/presets", {"action": "delete", "name": na})
                ok("预设：删除", d.get("ok") is True)
                lst2 = get(port, "/api/segatools/presets")
                ok("预设：删掉当前预设后 active 清空",
                   lst2.get("active") != na and not any(i.get("name") == na for i in lst2.get("items", [])))
            finally:
                for n in (na, nb, nc):
                    post(port, "/api/segatools/presets", {"action": "delete", "name": n})
                if prev_active:
                    post(port, "/api/segatools/presets", {"action": "activate", "name": prev_active})
                post(port, "/api/segatools/locate", {"path": ini_path})
                shutil.rmtree(tmpdir, ignore_errors=True)

        pcfg = None
        try:
            pcfg = get(port, "/api/plugin/config")
        except Exception:
            pass
        okd("/api/plugin/config 可用或有明确提示",
           pcfg is None or pcfg.get("ok") is True or pcfg.get("need_init") is True)
        if pcfg and pcfg.get("ok"):
            ok("有 values 扁平表", isinstance(pcfg.get("values"), dict) and len(pcfg["values"]) > 5)
            ok("sections 里每项都有 keys",
               all("keys" in s and "name" in s for s in pcfg.get("sections", [])))
            ok("backups 是数组", isinstance(pcfg.get("backups"), list))
            okd("给得出插件目录", bool(pcfg.get("dir")))

        code, _ = post(port, "/api/plugin/config", {"changes": {"server.port": "abc"}})
        ok("写 ini 会挡非法端口", code in (400, 404), "code=%s" % code)

        prof = get(port, "/api/plugin/profiles")
        okd("/api/plugin/profiles ok", prof.get("ok") is True)
        ok("profiles 有 items 数组", isinstance(prof.get("items"), list))

        # ---- 安装器：只测计划与 dry run，绝不往游戏目录写东西 ----
        plan = get(port, "/api/plugin/install")
        okd("/api/plugin/install 出得了计划", plan.get("dry_run") is True, json.dumps(plan.get("errors"), ensure_ascii=False)[:140])
        files = plan.get("files") or []
        names = [f.get("name") for f in files]
        okd("计划里有 asi", "chunithm_streamkit.asi" in names)
        ok("计划里有 ini 与 web", "chunithm_streamkit.ini" in names and any(n.startswith("web/") for n in names))
        asi_row = [f for f in files if f.get("name") == "chunithm_streamkit.asi"]
        ok("asi 源找得到（发布包或 build_zig）", bool(asi_row) and asi_row[0].get("action") != "missing",
           str(asi_row[0].get("from")) if asi_row else "no row")
        ok("asi 目标在 bin 根，不往子目录装",
           bool(asi_row) and os.path.basename(os.path.dirname(asi_row[0]["to"])).lower() != "chunithm_streamkit",
           str(asi_row[0].get("to")) if asi_row else "")
        ok("数据目录在启动器侧", "data" in (plan.get("data_dir") or "").replace("\\", "/").split("/"),
           str(plan.get("data_dir")))

        data_dir = plan.get("data_dir") or ""
        had_dir = os.path.isdir(data_dir)
        before_mtime = os.path.getmtime(data_dir) if had_dir else 0
        code, dry = post(port, "/api/plugin/install", {"dry_run": True})
        okd("POST dry_run 也回计划", code == 200 and dry.get("dry_run") is True and not dry.get("errors"),
           "code=%s %s" % (code, json.dumps(dry.get("errors"), ensure_ascii=False)[:120]))
        after_dir = os.path.isdir(data_dir)
        ok("dry run 没动磁盘", had_dir == after_dir and (not had_dir or os.path.getmtime(data_dir) == before_mtime),
           "%s -> %s" % (had_dir, after_dir))

        doc = get(port, "/api/plugin/doctor")
        okd("/api/plugin/doctor 有 verdict", doc.get("verdict") in
           ("not_installed", "not_loaded", "hooks_missing", "ok"), str(doc.get("verdict")))
        okd("doctor 带上发布包信息", "package_ok" in doc and "launcher_data" in doc)
        okd("doctor 带安装台账字段", "installed" in doc and "update_available" in doc)

        # 卸载：只测计划，不删东西
        up = get(port, "/api/plugin/uninstall")
        okd("/api/plugin/uninstall 出得了计划", up.get("dry_run") is True and up.get("ok") is True,
           json.dumps(up.get("errors"), ensure_ascii=False)[:120])
        okd("卸载计划带 files / notes", isinstance(up.get("files"), list) and isinstance(up.get("notes"), list))

        # ---- 设置页单一状态源（S1）：结构 + 与 doctor 结论一致 ----
        st = get(port, "/api/settings")
        ok("/api/settings 起来了", st.get("ok") is True)
        cap = st.get("capabilities") or {}
        ok("settings 有四项能力声明",
           all(isinstance(cap.get(k), bool) for k in ("gameDir", "segatools", "boot", "patch")),
           json.dumps(cap, ensure_ascii=False))
        ok("settings 的 verdict 与 doctor 一致（同一处判定）",
           (st.get("plugin") or {}).get("verdict") == doc.get("verdict"),
           "%s vs %s" % ((st.get("plugin") or {}).get("verdict"), doc.get("verdict")))
        okd("settings.paths.data 与 doctor.data_dir 一致",
            (st.get("paths") or {}).get("data") == doc.get("data_dir"),
            "%s vs %s" % ((st.get("paths") or {}).get("data"), doc.get("data_dir")))
        rows = st.get("files") or []
        groups = set((r.get("group") for r in rows))
        okd("settings.files 覆盖 song/score/live 三组", {"song", "score", "live"} <= groups, str(sorted(groups)))
        okd("settings.files 每行都有 exists/bytes/mtime", len(rows) >= 8 and
            all(isinstance(r.get("exists"), bool) and isinstance(r.get("bytes"), int)
                and isinstance(r.get("mtime"), int) and bool(r.get("path")) for r in rows),
            "rows=%d" % len(rows))
        counted = [r for r in rows if r.get("exists") and
                   (r.get("name", "").endswith(".tsv") or r.get("name", "").endswith(".json"))]
        okd("settings.files 的 tsv/json 带条数 entries",
            len(counted) > 0 and all(isinstance(r.get("entries"), int) for r in counted),
            str([(r.get("name"), r.get("entries")) for r in counted])[:160])
        boot = (st.get("display") or {}).get("boot") or {}
        okd("settings.display.boot 用真实支持的刷新率",
            boot.get("ok") is True and isinstance(boot.get("modes"), list) and len(boot.get("modes") or []) > 0
            and all(isinstance(x, int) for x in boot["modes"]),
            json.dumps(boot, ensure_ascii=False)[:120])
        okd("settings.segatools.sections > 0",
            isinstance((st.get("segatools") or {}).get("sections"), int)
            and (st.get("segatools") or {}).get("sections", 0) > 0,
            json.dumps(st.get("segatools"), ensure_ascii=False))

        # ---- 曲库：查询能回，同步不确认就不动盘 ----
        sdb = get(port, "/api/songdb/search?q=test&limit=3")
        ok("/api/songdb/search 回得来", sdb.get("ok") is True and isinstance(sdb.get("items"), list))
        okd("search 带 exists/total", isinstance(sdb.get("exists"), bool) and isinstance(sdb.get("total"), int))
        meta = get(port, "/api/songdb/meta")
        ok("/api/songdb/meta 回得来",
           meta.get("ok") is True and isinstance(meta.get("genres"), list) and isinstance(meta.get("versions"), list))
        okd("meta 带等级清单（13 / 13+ 这种写法）",
            isinstance(meta.get("levels"), list) and any("+" in str(x) for x in (meta.get("levels") or [])),
            str((meta.get("levels") or [])[-6:]))
        lv = get(port, "/api/songdb/search?level=14%2B&sort=level&limit=5")
        okd("按等级筛选能用",
            lv.get("ok") is True and isinstance(lv.get("total"), int),
            "total=%s" % lv.get("total"))
        flt = get(port, "/api/songdb/search?diff=3&min=14&sort=level&limit=5")
        okd("曲库筛选 + 排序能用",
            flt.get("ok") is True and isinstance(flt.get("total"), int) and isinstance(flt.get("items"), list),
            "total=%s" % flt.get("total"))
        code, splan = post(port, "/api/songdb/sync", {})
        okd("同步不带 confirm 会被挡住",
            (code == 409 and splan.get("needs_confirm") is True) or code == 404,
            "code=%s %s" % (code, json.dumps(splan, ensure_ascii=False)[:120]))

        # ---- 账号卡号：只读 + 打码 + 两道闸 ----
        card = get(port, "/api/card")
        ok("/api/card 起来了", card.get("ok") is True and isinstance(card.get("presets"), list))
        okd("卡号是打码的（不出现完整 20 位）",
            ("•" in (card.get("current_masked") or "")) and
            len((card.get("current_masked") or "").replace(" ", "").replace("•", "")) <= 8,
            str(card.get("current_masked")))
        ccode, _c = post(port, "/api/card/save", {"name": "x", "card": "123"})
        ok("卡号位数不对会被挡", ccode == 400, "code=%s" % ccode)
        if card.get("exists") and card.get("game_bin"):
            scode, _s = post(port, "/api/card/switch", {"card": "0" * 20})
            okd("换卡号不确认会被挡", scode == 409, "code=%s" % scode)

        cacheRow = [d for d in (st.get("dirs") or []) if d.get("name") == "cache"]
        okd("settings 里 cache 行带上限", bool(cacheRow) and isinstance(cacheRow[0].get("limit_mb"), int),
            str(cacheRow)[:120])
        lcode, _l = post(port, "/api/cache/limit", {"mb": -5})
        ok("缓存上限不接受负数", lcode == 400, "code=%s" % lcode)
        ok("/api/settings 带显示开关摘要",
           isinstance((st.get("uiflags") or {}).get("total"), list) and
           isinstance((st.get("uiflags") or {}).get("off"), list))
        rcode, _r = post(port, "/api/data/reset", {"target": "etc"})
        ok("复位只认三个目标", rcode == 400, "code=%s" % rcode)
        pcode, _p = post(port, "/api/data/purge", {"target": "../../etc"})
        ok("清理只认 cache / logs", pcode == 400, "code=%s" % pcode)
        bcode, _b = post(port, "/api/best/import", {"path": "Z:/nope.json"})
        ok("导入成绩：文件不存在会被挡", bcode == 400, "code=%s" % bcode)

        # ---- 显示开关：判定数 + 计分方式都要有落脚点 ----
        uf = get(port, "/api/ui/flags")
        ok("/api/ui/flags 带判定数键", isinstance((uf.get("flags") or {}).get("judgecount"), bool),
           str((uf.get("flags") or {}).get("judgecount")))
        ok("/api/ui/flags 带计分方式", uf.get("scoremode") in ("plus", "minus"), str(uf.get("scoremode")))

        ok("/api/settings 带 hook 状态字段",
           "hooks" in (st.get("plugin") or {}) and "hooks_ok" in (st.get("plugin") or {}))

        # ---- 叠层静态页：启动器自己也能当 OBS 的源 ----
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/web/index.html" % port, timeout=5) as r:
                html = r.read().decode("utf-8", "replace")
                ok("/web/index.html 由启动器直接提供", "queuePanel" in html and r.status == 200)
        except Exception as e:
            ok("/web/index.html 由启动器直接提供", False, str(e))
        # 用裸 socket 发原始路径，绕开 urllib 的 .. 规范化
        def _raw_get(p):
            import socket as _s
            sk = _s.create_connection(("127.0.0.1", port), timeout=5)
            sk.sendall(("GET %s HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n" % p).encode())
            buf = b""
            while True:
                chunk = sk.recv(4096)
                if not chunk:
                    break
                buf += chunk
            sk.close()
            try:
                return int(buf.split(b" ")[1])
            except Exception:
                return 0

        def _raw_get_body(p):
            import socket as _s
            sk = _s.create_connection(("127.0.0.1", port), timeout=5)
            sk.sendall(("GET %s HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n" % p).encode())
            buf = b""
            while True:
                chunk = sk.recv(8192)
                if not chunk:
                    break
                buf += chunk
            sk.close()
            return buf.decode("utf-8", "replace")

        tbody = _raw_get_body("/web/../launcher/Server.cs") + _raw_get_body("/web/%2e%2e/launcher/Server.cs")
        ok("静态路由挡目录穿越（没把源码发出去）",
           "namespace StreamKit.Launcher" not in tbody and "private void ServeWebFile" not in tbody,
           tbody[:120])

        # /api/status 每 2 秒被轮询：连续调三次都必须 ok（缓存节点二次挂载会炸）
        sts = [get(port, "/api/status") for _ in range(3)]
        ok("/api/status 连续三次都 ok", all(bool(x.get("ok")) for x in sts),
           str([x.get("error") for x in sts if not x.get("ok")])[:120])

        # /api/launch 不测：会真的把 chusanApp.exe 拉起来
        ok("（跳过 /api/launch，避免真的拉起游戏）", True)

        print("== 首页 ==")
        with urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=5) as r:
            body = r.read().decode("utf-8", "replace")
        ok("launcher.html 能取到", "Chunithm Streamkit" in body)
        ok("已摘掉 dev.js", "dev.js" not in body)
        ok("已摘掉 dev.css", "dev.css" not in body)
        ok("已注入 app.js", "/ui-shell/app.js" in body)
        ok("已注入 app.css", "/ui-shell/app.css" in body)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()

    # 界面文件双份维护：design/*.html|css 构建时拷成 dist/ui/*。
    # 只改一边等于改了半个应用，这里直接比对，不一致就是失败。
    try:
        design = os.path.join(os.path.dirname(HERE), "design")
        ui = os.path.join(HERE, "dist", "ui")
        pairs = [("launcher.html", "launcher.html"), ("home.css", "home.css"),
                 ("dash.css", "dash.css"), ("flat.css", "flat.css")]
        for a, b in pairs:
            pa, pb = os.path.join(design, a), os.path.join(ui, b)
            if not (os.path.exists(pa) and os.path.exists(pb)):
                continue
            with open(pa, "rb") as fa, open(pb, "rb") as fb:
                same = fa.read() == fb.read()
            ok("design/%s 与 dist/ui/%s 一致" % (a, b), same,
               "" if same else "只改了一边？重新 build-launcher 或手动同步")
    except Exception as e:
        ok("design 与 dist/ui 一致性检查", False, str(e))

    print("")
    print("%d passed, %d failed" % (passed, failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
