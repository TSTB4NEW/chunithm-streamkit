#!/usr/bin/env python3
"""弹幕平台卡自检：静态结构 + 运行时状态字段。

    python launcher/check-dm.py [--exe 路径] [--port 端口]

这张卡出过两次「看着改了、其实没生效」的事故（同名函数写了两份、
旧函数还在读已经删掉的 .lvline），所以这里把规则钉成断言：
  · app.js 里只允许存在一份 paintDmCard / bindDmCard
  · 旧实现的名字一个都不许留
  · 卡片读的每个 id 必须在 design/launcher.html 里真实存在
  · /api/dm/status 必须给出卡要用的字段，且绝不带令牌内容
"""
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP_JS = os.path.join(HERE, "ui-shell", "app.js")
DESIGN = os.path.join(ROOT, "design", "launcher.html")
DEFAULT_EXES = [
    os.path.join(HERE, "dist", "ChunithmBililiveKit.Launcher.exe"),
    os.path.join(HERE, "bin", "Debug", "net6.0-windows", "ChunithmBililiveKit.Launcher.exe"),
]
LOG = os.path.join(os.environ.get("LOCALAPPDATA", ""), "ChunithmBililiveKit", "launcher.log")
GAME_BIN = os.environ.get("CSK_GAME_BIN", r"X:\Game\Chunithm\SDHD - MATE\bin")
INI = os.path.join(GAME_BIN, "chunithm_streamkit", "chunithm_streamkit.ini")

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


def get(port, path, timeout=3.0):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"_status": e.code, "_body": e.read().decode("utf-8", "replace")[:200]}
    except Exception as e:
        return {"_error": str(e)}


def post(port, path, body=None, timeout=6.0):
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
            return e.code, {"error": "non-json"}
    except Exception as e:
        return 0, {"error": str(e)}


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def dm_block(js):
    """切出弹幕卡那一段，静态检查只看这一段，别把别的控件算进来。"""
    a = js.find("弹幕平台卡：三段")
    b = js.find("预览内容开关")
    return js[a:b] if a >= 0 and b > a else ""


def main():
    port, exe = None, None
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == "--port" and i + 1 < len(args):
            port = int(args[i + 1])
        if a == "--exe" and i + 1 < len(args):
            exe = args[i + 1]

    with open(APP_JS, "r", encoding="utf-8") as f:
        js = f.read()
    with open(DESIGN, "r", encoding="utf-8", errors="replace") as f:
        html = f.read()
    blk = dm_block(js)

    print("== 静态：只有一份实现 ==")
    ok("切到了弹幕卡那一段", len(blk) > 3000, str(len(blk)))
    ok("paintDmCard 只定义一次", len(re.findall(r"function\s+paintDmCard\s*\(", js)) == 1)
    ok("bindDmCard 只定义一次", len(re.findall(r"function\s+bindDmCard\s*\(", js)) == 1)
    for dead in ("paintDmStatus", "bindLoginHints", "bindDmActions"):
        ok("旧实现 " + dead + " 已清掉", dead not in js)

    print("== 静态：卡上每个 id 都真实存在 ==")
    ids = set(re.findall(r"getElementById\('([A-Za-z0-9_]+)'\)", blk))
    ids |= set(re.findall(r"dm(?:Dot|Text|Cap)\('([A-Za-z0-9_]+)'", blk))
    missing = sorted(i for i in ids if ('id="%s"' % i) not in html)
    ok("引用的 id 共 %d 个" % len(ids), len(ids) >= 15, str(len(ids)))
    ok("没有指向不存在的元素", not missing, ",".join(missing))

    print("== 静态：不留真人信息、不暴露密钥 ==")
    ok("没有写死房间号", "21953709" not in html)
    ok("没有写死频道名", "tstimebeat" not in html)
    ok("令牌输入框是 password", 'type="password" id="twToken"' in html)
    m = re.search(r'<input[^>]*id="twToken"[^>]*>', html)
    ok("令牌框没有预填 value", bool(m) and "value=" not in m.group(0))
    ok("教程段落够多", html.count('class="dm-help"') >= 4, str(html.count('class="dm-help"')))

    print("== 静态：直播页不该自己刷预览 ==")
    ok("没有『任意点击就重绑预览』的监听",
       "function () { setTimeout(fixFrames, 400); }" not in js)
    ok("弹幕预览只在地址变了才改 src",
       "if (f.getAttribute('src') !== next) f.setAttribute('src', next);\n        continue;" in js)
    i_card = html.find('>发送弹幕<')
    i_in = html.find('id="sendIn"')
    i_next = html.find('<div class="card">', i_card) if i_card >= 0 else -1
    ok("发送框是独立一张卡", 0 <= i_card < i_in < i_next,
       "card=%d in=%d next=%d" % (i_card, i_in, i_next))
    ok("预览卡里不再有 OBS 地址行",
       'value="http://127.0.0.1:8770/chat.html"' not in html)
    ok("预览用 nohint（不弹提示框）", "nohint" in js and "NOHINT" in
       open(os.path.join(ROOT, "web", "chat.html"), encoding="utf-8").read())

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

    print("== 运行时：状态接口 ==")
    print("exe  %s  port %d" % (exe, port))
    # 检查过程会写 ini（room / token），结束必须原样还回去 ——
    # 以前这里直接写空 token，把用户存的 Twitch 令牌清掉了。
    ini_snapshot = None
    try:
        with open(INI, "rb") as f:
            ini_snapshot = f.read()
    except Exception:
        pass
    # --multi：并行跑多个套件时别被单实例锁挡掉
    proc = subprocess.Popen([exe, "--multi", "--dev", "--port=%d" % port])
    try:
        deadline = time.time() + 25
        st = None
        while time.time() < deadline:
            time.sleep(0.6)
            st = get(port, "/api/dm/status")
            if isinstance(st, dict) and st.get("ok"):
                break
        ok("启动器起来了", isinstance(st, dict) and st.get("ok") is True, json.dumps(st)[:160])
        if not (isinstance(st, dict) and st.get("ok")):
            return 1
        b = st.get("bili") or {}
        t = st.get("twitch") or {}
        for k in ("logged_in", "uid", "room", "room_set", "online", "state", "can_send"):
            ok("bili 有字段 " + k, k in b)
        # 发弹幕走 HTTP，不需要 WS；所以能不能发只取决于有没有登录
        ok("bili can_send 只看登录态", bool(b.get("can_send")) == bool(b.get("logged_in")),
           "can_send=%s logged_in=%s" % (b.get("can_send"), b.get("logged_in")))
        ok("twitch can_send 要令牌且已连上",
           bool(t.get("can_send")) == (bool(t.get("oauth_set")) and bool(t.get("authed"))))
        for k in ("channel", "channel_set", "joined", "authed", "oauth_set", "oauth_len", "can_send"):
            ok("twitch 有字段 " + k, k in t)

        raw = json.dumps(st, ensure_ascii=False)
        ok("状态里没有任何令牌内容", "oauth:" not in raw and "SESSDATA" not in raw)
        ok("房间号要么空要么纯数字", re.fullmatch(r"\d*", str(b.get("room_set") or "")) is not None, repr(b.get("room_set")))
        ok("频道名是小写或空", re.fullmatch(r"[a-z0-9_]*", str(t.get("channel_set") or "")) is not None, repr(t.get("channel_set")))
        ok("令牌长度只回数字", isinstance(t.get("oauth_len"), (int, float)))

        print("== 运行时：保存接口挡坏值 ==")
        code, body = post(port, "/api/dm/save", {"room": "abc"})
        ok("非数字房间号被拒", code == 400, "%s %s" % (code, body))
        code, body = post(port, "/api/dm/save", {"token": "oauth:check-dm-probe"})
        ok("令牌能写进去", code == 200 and body.get("ok") is True, "%s %s" % (code, body))
        st_t = get(port, "/api/dm/status").get("twitch") or {}
        ok("写进去后只看到长度", int(st_t.get("oauth_len") or 0) > 0 and not st_t.get("token"))
        code, body = post(port, "/api/dm/save", {})
        ok("空请求被拒", code == 400, "%s %s" % (code, body))
        print("== 运行时：重连不会把事件挂第二遍 ==")
        # 同一个 bug 的现场：每保存一次房间就重新 StartDanmaku 一次，
        # 事件 += 两次 → 同一条弹幕进列表两遍。这里看日志里状态行有没有成对重复。
        try:
            def state_lines():
                out = []
                try:
                    with open(LOG, "r", encoding="utf-8", errors="replace") as f:
                        for ln in f.readlines()[-800:]:
                            if "dm state: " in ln:
                                out.append(ln.split("dm state: ", 1)[1].strip())
                except Exception:
                    pass
                return out

            def connecting_count():
                n = 0
                try:
                    with open(LOG, "r", encoding="utf-8", errors="replace") as f:
                        for ln in f.readlines()[-800:]:
                            if "dm state: connecting" in ln and "ms" not in ln.lower():
                                n += 1
                except Exception:
                    pass
                return n
            old_room = str(b.get("room_set") or "")
            # 用一个不存在的房间号：它会解析失败，所以只会打 room-not-found 而不是
            # connecting，断言就按"有没有状态事件"算，别绑死某个状态名
            n0 = len(state_lines())
            post(port, "/api/dm/save", {"room": "999999999"})
            time.sleep(4.0)
            n1 = len(state_lines())
            ok("保存后真的去连了", n1 > n0, "状态行 %d -> %d" % (n0, n1))
            # 事件被挂两遍时，每次状态变化都会连着打两行一样的；正常重试是
            # connecting / room-not-found 交替，不会相邻重复。
            seq = state_lines()[-14:]
            dup = [(i, seq[i]) for i in range(1, len(seq)) if seq[i] == seq[i - 1]]
            ok("状态事件没有相邻重复（没挂两遍）", not dup, str(dup[:3]))
        finally:
            # 还原成原来的房间号（空就保持空），别把测试值留在人家 ini 里
            try:
                post(port, "/api/dm/save", {"room": old_room})
            except Exception:
                pass
            time.sleep(0.6)

        st2 = get(port, "/api/dm/status")
        room_after = str(((st2.get("bili") or {}).get("room_set") or ""))
        ok("坏值没写进 ini", room_after == str(b.get("room_set") or ""),
           "%r -> %r" % (b.get("room_set"), room_after))
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=8)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        # 把 ini 还原成检查前的样子（房间号 / 令牌一个字都不能动）
        if ini_snapshot is not None:
            try:
                with open(INI, "rb") as f:
                    now = f.read()
                if now != ini_snapshot:
                    with open(INI, "wb") as f:
                        f.write(ini_snapshot)
                    print("  [i]    ini 已还原成检查前的状态")
            except Exception as ex:
                print("  [warn] ini 还原失败：%s" % ex)

    print()
    print("%d passed, %d failed" % (passed, failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
