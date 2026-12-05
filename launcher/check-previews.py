# -*- coding: utf-8 -*-
"""预览框交互检查：切页后每个预览都有控制栏、默认可交互、拖动模式让出事件、切回来位移不丢。

注意：启动器只认 --key=value 形式的参数（Program.cs LaunchOptions.Parse），
写成 "--jsfile", path 会被整条忽略，脚本根本没注入 —— 那样测试会读到上一次的旧日志而假通过。
所以这里统一用 = 形式，并给每次注入加一个随机 token，只认本次运行的结果。
"""
import json, subprocess, sys, socket, os, tempfile, uuid

ROOT = r"X:\AI\DSH\chunithm tools\chunithm-streamkit"
EXE = os.path.join(ROOT, "launcher", "dist", "ChunithmBililiveKit.Launcher.exe")
LOG = os.path.expandvars(r"%LOCALAPPDATA%\ChunithmBililiveKit\launcher.log")

JS = ("[].slice.call(document.querySelectorAll('.rail-item')).filter(function(e){return e.dataset.p=='%s'})[0].click();\n"
      "setTimeout(function(){var a=window.__cskPreviewAudit?window.__cskPreviewAudit():null;\n"
      "window.chrome.webview.postMessage(JSON.stringify({cmd:'log',msg:'PVA __TOKEN__ '+JSON.stringify(a)}));},3200);void 0\n")


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def lines_now():
    try:
        return open(LOG, encoding="utf-8", errors="ignore").read().splitlines()
    except FileNotFoundError:
        return []


def run(page, token):
    js = os.path.join(tempfile.gettempdir(), "csk_pva.js")
    with open(js, "w", encoding="utf-8") as f:
        f.write((JS % page).replace("__TOKEN__", token))
    shot = os.path.join(tempfile.gettempdir(), "csk_pva_%s.png" % page)
    before = len(lines_now())
    p = subprocess.Popen([EXE, "--multi", "--port=%d" % free_port(),
                          "--jsfile=" + js, "--shotdelay=6500", "--shot=" + shot],
                         cwd=os.path.dirname(EXE), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        p.wait(timeout=40)
    except subprocess.TimeoutExpired:
        p.kill()
        subprocess.run(["taskkill", "/F", "/IM", os.path.basename(EXE)], capture_output=True)
    mine = [l for l in lines_now()[before:] if token in l]
    if not mine:
        return None
    return json.loads(mine[-1].split(token + " ", 1)[1])


data_all, fails = [], []
# 别把这两页并行：两个启动器会同时往同一份 launcher.log 里写，
# 并发 Append 会丢行，后面跑别的套件就读不到审计结果（实测 ui/dm 各挂过一次）
for page in ("3", "4"):
    token = "PVATOK" + uuid.uuid4().hex[:6]
    res = run(page, token)
    if res is None:
        fails.append("页 %s 没拿到审计结果（注入没跑起来）" % page)
        continue
    data_all.extend(res)

names = []
for it in data_all:
    names.append(it.get("name", "?"))
    if not it.get("ok"):
        fails.append("%s %s" % (it["name"], it.get("why", "bad")))
        continue
    if not it["bar"]:
        fails.append("%s 无控制栏" % it["name"])
    if it["mode"] != "interact":
        fails.append("%s 默认模式=%s" % (it["name"], it["mode"]))
    if it["pe"] != "auto":
        fails.append("%s 操作模式 pe=%s" % (it["name"], it["pe"]))
    if (it.get("pan") or {}).get("pe") != "none":
        fails.append("%s 拖动模式 pe=%s" % (it["name"], (it.get("pan") or {}).get("pe")))
    b = it.get("back") or {}
    if b.get("pe") != "auto":
        fails.append("%s 切回后 pe=%s" % (it["name"], b.get("pe")))
    if (b.get("transform") or "") != (it.get("transform") or ""):
        fails.append("%s 切模式后位移被重置" % it["name"])

print("已检查预览:", ",".join(names) or "(无)")
print(("FAIL " + "; ".join(fails)) if fails else "全部预览交互正常（%d 项）" % (len(data_all) * 6))
sys.exit(1 if fails else 0)
