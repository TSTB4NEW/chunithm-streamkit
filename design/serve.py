"""界面预览服务器 —— 只给 design/ 调试用，不进发布包。

    python serve.py            # 默认 8899
    python serve.py 8900

- 以 chunithm-streamkit 为根，所以 ../web/mascot_*.webp 能正常加载
- 所有响应带 no-store，改完 CSS 直接刷新就能看到
- 只监听 127.0.0.1
"""
import json
import os
import re
import shutil
import sys
import time
import urllib.parse
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENTRY = "/design/launcher.html"
GAME_BIN = os.environ.get("CSK_GAME_BIN", r"X:\Game\Chunithm\SDHD - MATE\bin")
GAME_EXE = os.path.join(GAME_BIN, "chusanApp.exe")
CHUSAN_OVERRIDE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".chusan-path")
SEGATOOLS = os.environ.get("SEGATOOLS_INI", os.path.join(GAME_BIN, "segatools.ini"))
SEGATOOLS_OVERRIDE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".segatools-path")
PATCH_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "chunithm-patch")
PATCH_DIR = os.path.abspath(PATCH_DIR)
PYTHON_EXE = sys.executable or "python"


SESSION = {"token": ''.join(__import__('secrets').choice('0123456789abcdef') for _ in range(16)),
           "paired": 0}


def lan_ip():
    import socket as _s
    try:
        sk = _s.socket(_s.AF_INET, _s.SOCK_DGRAM)
        sk.connect(("8.8.8.8", 80))
        ip = sk.getsockname()[0]
        sk.close()
        return ip
    except Exception:
        return "127.0.0.1"


def find_segatools():
    """先在游戏目录找，再往上两层的常见位置找；都没有就返回 None。"""
    if os.path.isfile(SEGATOOLS_OVERRIDE):
        with open(SEGATOOLS_OVERRIDE, "r", encoding="utf-8") as f:
            p = f.read().strip()
        if p and os.path.isfile(p):
            return p
    cands = [os.path.join(GAME_BIN, "segatools.ini"),
             os.path.join(GAME_BIN, "..", "segatools.ini"),
             os.path.join(os.path.dirname(GAME_BIN), "segatools.ini")]
    for c in cands:
        c = os.path.abspath(c)
        if os.path.isfile(c):
            return c
    return None


def parse_ini(path):
    """按行解析，保留行号与该键上方的注释，供精确回写与界面展示。"""
    with open(path, "r", encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    sections, cur = [], None
    pending = []
    for i, raw in enumerate(lines):
        line = raw.strip()
        if not line:
            pending = []
            continue
        if line[0] in ";#":
            pending.append(line.lstrip(";# ").rstrip())
            continue
        m = re.match(r"^\[([^\]]+)\]$", line)
        if m:
            cur = {"name": m.group(1), "comment": " ".join(pending), "keys": []}
            sections.append(cur)
            pending = []
            continue
        if cur is None or "=" not in raw:
            pending = []
            continue
        k, v = raw.split("=", 1)
        cur["keys"].append({
            "key": k.strip(),
            "value": v.strip(),
            "line": i,
            "comment": " ".join(pending),
        })
        pending = []
    return sections, lines


def _presets_path():
    p = find_segatools() or SEGATOOLS
    return os.path.join(os.path.dirname(p), "segatools.presets.json")


def load_presets():
    if not os.path.isfile(_presets_path()):
        return {}
    try:
        with open(_presets_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_presets(data):
    with open(_presets_path(), "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def all_values(path):
    sections, _ = parse_ini(path)
    out = {}
    for sec in sections:
        for item in sec["keys"]:
            out[sec["name"] + "." + item["key"]] = item["value"]
    return out


def save_ini(path, changes):
    """只替换指定键的 value，保留注释、顺序、空行。"""
    sections, lines = parse_ini(path)
    index = {}
    for sec in sections:
        for item in sec["keys"]:
            index[sec["name"] + "." + item["key"]] = item["line"]
    applied = []
    for full, value in changes.items():
        if full not in index:
            continue
        i = index[full]
        raw = lines[i]
        k = raw.split("=", 1)[0]
        lines[i] = k + "=" + str(value)
        applied.append(full)
    if applied:
        bak = path + ".bak"
        shutil.copy2(path, bak)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
    return applied


# ---------------- 预览模式：启动器侧接口 ----------------
# serve.py 只负责设计稿预览，没有真后端。启动器有 36 条 /api/* 路由，这里把只读的补成
# 看得懂的假数据（能读真 ini 就读真的），写操作一律回 preview=true —— 
# 让浏览器预览里点按钮得到「只在启动器窗口里能做」，而不是 undefined / 404 / 未知错误。
PLUGIN_DIR = os.path.join(GAME_BIN, "chunithm_streamkit")
PLUGIN_INI = os.path.join(PLUGIN_DIR, "chunithm_streamkit.ini")
PLUGIN_ASI = os.path.join(GAME_BIN, "chunithm_streamkit.asi")


def _preview_only(route):
    return {"ok": False, "preview": True, "route": route,
            "error": "浏览器预览没有真后端：这个操作只在启动器窗口里可用"}


def _mtime(path):
    try:
        return int(os.path.getmtime(path) * 1000)
    except Exception:
        return 0


def preview_get(path):
    """只读接口的预览实现；不认识的返回 None，交给 _preview_only。"""
    if path.startswith("/api/status"):
        return {"ok": True, "preview": True, "game_running": False, "amdaemon_running": False,
                "plugin_up": False, "queue_enabled": False, "game_bin": GAME_BIN,
                "exe": GAME_EXE if os.path.isfile(GAME_EXE) else None,
                "launch_target": GAME_EXE, "launch_note": "预览模式不会真的启动",
                "version": "preview", "port": 0, "mem_mb": 0, "mem_peak_mb": 0,
                "run": {"running": False, "start": 0, "end": 0, "ready_ms": 0},
                "ini_mtime": _mtime(PLUGIN_INI),
                "best_mtime": _mtime(os.path.join(PLUGIN_DIR, "web", "best.json"))}
    if path.startswith("/api/plugin/doctor"):
        hints = [f for f in ("chusanhook.dll", "segatools.ini", "inject.exe", "chusanApp.exe")
                 if os.path.isfile(os.path.join(GAME_BIN, f))]
        asi = os.path.isfile(PLUGIN_ASI)
        return {"ok": True, "preview": True, "game_bin": GAME_BIN,
                "config_dir": PLUGIN_DIR, "data_dir": PLUGIN_DIR, "data_in_game_dir": True,
                "asi": asi, "asi_path": PLUGIN_ASI,
                "asi_stray": os.path.isfile(os.path.join(PLUGIN_DIR, "chunithm_streamkit.asi")),
                "loader_hints": hints,
                "loader": ("chusanhook.dll" in hints) or ("segatools.ini" in hints),
                "plugin_up": False,
                "verdict": "not_loaded" if asi else "not_installed",
                "package_dir": "", "package_ok": False, "launcher_data": "",
                "installed": None, "update_available": None, "installed_source": None}
    if path.startswith("/api/plugin/config"):
        if not os.path.isfile(PLUGIN_INI):
            return {"ok": False, "need_init": True, "preview": True,
                    "hint": "预览模式下没找到插件 ini", "expect": PLUGIN_INI}
        sections, _ = parse_ini(PLUGIN_INI)
        return {"ok": True, "preview": True, "sections": sections,
                "values": all_values(PLUGIN_INI), "dir": PLUGIN_DIR,
                "backups": [], "profiles": PLUGIN_DIR, "log": {}}
    if path.startswith("/api/plugin/profiles"):
        return {"ok": True, "preview": True, "items": []}
    if path.startswith("/api/dm/status"):
        return {"ok": True, "preview": True,
                "bili": {"logged_in": False}, "twitch": {"channel": "", "state": "idle"}}
    if path.startswith("/api/plugin/health"):
        return {"ok": False, "preview": True, "error": "预览模式没有运行中的插件"}
    if path.startswith("/api/plugin/install"):
        return {"ok": False, "dry_run": True, "preview": True, "game_bin": GAME_BIN,
                "data_dir": "", "files": [], "counts": {}, "warnings": [], "notes": [],
                "errors": ["浏览器预览不往游戏目录写文件"]}
    if path.startswith("/api/plugin/uninstall"):
        return {"ok": False, "dry_run": True, "preview": True, "game_bin": GAME_BIN,
                "files": [], "notes": [], "deleted": 0,
                "errors": ["浏览器预览不删游戏目录里的文件"]}
    if path.startswith("/api/ui/flags"):
        return {"ok": True, "preview": True, "flags": {}}
    if path.startswith("/api/state"):
        return {"ok": False, "preview": True, "error": "预览模式没有游戏数据"}
    if path.startswith("/api/best"):
        return {"ok": True, "preview": True, "items": []}
    if path.startswith("/api/chat/status"):
        return {"ok": False, "preview": True, "error": "预览模式没有弹幕连接"}
    if path.startswith("/api/songreq/limit"):
        return {"ok": True, "preview": True, "max_per_user": 0, "max": 12}
    return None


# ---------------- 显示模式（Win32） ----------------
def _devmode():
    import ctypes
    from ctypes import wintypes
    class DEVMODE(ctypes.Structure):
        _fields_ = [
            ("dmDeviceName", wintypes.WCHAR * 32),
            ("dmSpecVersion", wintypes.WORD), ("dmDriverVersion", wintypes.WORD),
            ("dmSize", wintypes.WORD), ("dmDriverExtra", wintypes.WORD),
            ("dmFields", wintypes.DWORD),
            ("dmPositionX", wintypes.LONG), ("dmPositionY", wintypes.LONG),
            ("dmDisplayOrientation", wintypes.DWORD), ("dmDisplayFixedOutput", wintypes.DWORD),
            ("dmColor", wintypes.SHORT), ("dmDuplex", wintypes.SHORT),
            ("dmYResolution", wintypes.SHORT), ("dmTTOption", wintypes.SHORT),
            ("dmCollate", wintypes.SHORT), ("dmFormName", wintypes.WCHAR * 32),
            ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD),
            ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD),
            ("dmDisplayFlags", wintypes.DWORD), ("dmDisplayFrequency", wintypes.DWORD),
            ("dmICMMethod", wintypes.DWORD), ("dmICMIntent", wintypes.DWORD),
            ("dmMediaType", wintypes.DWORD), ("dmDitherType", wintypes.DWORD),
            ("dmReserved1", wintypes.DWORD), ("dmReserved2", wintypes.DWORD),
            ("dmPanningWidth", wintypes.DWORD), ("dmPanningHeight", wintypes.DWORD),
        ]
    dm = DEVMODE()
    dm.dmSize = ctypes.sizeof(DEVMODE)
    return dm


def display_current():
    import ctypes
    dm = _devmode()
    if not ctypes.windll.user32.EnumDisplaySettingsW(None, -1, ctypes.byref(dm)):
        return None
    return {"width": dm.dmPelsWidth, "height": dm.dmPelsHeight,
            "hz": dm.dmDisplayFrequency, "bpp": dm.dmBitsPerPel}


def display_modes(w, h):
    import ctypes
    dm = _devmode()
    freqs = set()
    i = 0
    while ctypes.windll.user32.EnumDisplaySettingsW(None, i, ctypes.byref(dm)):
        if dm.dmPelsWidth == w and dm.dmPelsHeight == h and dm.dmDisplayFrequency > 1:
            freqs.add(dm.dmDisplayFrequency)
        i += 1
    return sorted(freqs)


def display_apply(w, h, hz):
    import ctypes
    dm = _devmode()
    if not ctypes.windll.user32.EnumDisplaySettingsW(None, -1, ctypes.byref(dm)):
        return False, "读不到当前显示模式"
    dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency = w, h, hz
    dm.dmFields = 0x80000 | 0x100000 | 0x400000
    r = ctypes.windll.user32.ChangeDisplaySettingsW(ctypes.byref(dm), 0)
    return r == 0, ("ok" if r == 0 else "ChangeDisplaySettings 返回 %d" % r)


DISPLAY_STATE = os.path.join(os.path.dirname(SEGATOOLS_OVERRIDE), ".display-saved.json")


def display_save():
    cur = display_current()
    if cur:
        with open(DISPLAY_STATE, "w", encoding="utf-8") as f:
            json.dump(cur, f)
    return cur


def display_restore():
    if not os.path.isfile(DISPLAY_STATE):
        return False, "没有保存过模式"
    with open(DISPLAY_STATE, "r", encoding="utf-8") as f:
        st = json.load(f)
    ok, msg = display_apply(st["width"], st["height"], st["hz"])
    return ok, msg


# ---------------- chusanApp.exe 补丁 ----------------
def find_chusan():
    """定位 chusanApp.exe：用户在面板里指定的优先，其次游戏目录。"""
    if os.path.isfile(CHUSAN_OVERRIDE):
        with open(CHUSAN_OVERRIDE, "r", encoding="utf-8") as f:
            p = f.read().strip()
        if p and os.path.isfile(p):
            return p
    for c in (GAME_EXE, os.path.join(GAME_BIN, "..", "chusanApp.exe")):
        c = os.path.abspath(c)
        if os.path.isfile(c):
            return c
    return None


def patch_module():
    import importlib.util
    path = os.path.join(PATCH_DIR, "chuni_patch.py")
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location("chuni_patch_mod", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


KEYS = ["map", "tracks", "clamp", "total"]


def patch_status():
    mod = patch_module()
    if mod is None:
        return {"ok": False, "error": "找不到 chuni_patch.py"}
    exe = find_chusan()
    if not exe:
        return {"ok": False, "need_locate": True, "hint": "没找到 chusanApp.exe，请手动指定",
                "game_bin": GAME_BIN}
    with open(exe, "rb") as f:
        data = bytearray(f.read())
    backup = exe + mod.BACKUP_SUFFIX
    items, all_on = [], True
    LABEL = {"tracks": "曲数上限"}
    for idx, (name, hits, _) in enumerate(mod.collect(data)):
        key = KEYS[idx] if idx < len(KEYS) else str(idx)
        name = LABEL.get(key, name)
        if not hits:
            items.append({"key": key, "name": name, "state": "missing", "offset": None})
            all_on = False
            continue
        states, offs, cur_val = [], [], None
        for off, old, new in hits:
            cur = data[off]
            states.append("on" if cur == new else ("off" if cur == old else "unknown"))
            offs.append("0x%X" % off)
        if key == "tracks":
            cur_val = int.from_bytes(data[hits[0][0]:hits[0][0] + 4], "little")
        st = "on" if all(x == "on" for x in states) else ("off" if all(x == "off" for x in states) else "mixed")
        if st != "on":
            all_on = False
        items.append({"key": key, "name": name, "state": st, "offset": offs[0],
                      "offsets": offs, "count": len(hits), "tracks_now": cur_val})
    bak = None
    if os.path.isfile(backup):
        stt = os.stat(backup)
        bak = {"path": backup, "size": stt.st_size,
               "time": time.strftime("%Y-%m-%d %H:%M", time.localtime(stt.st_mtime))}
    return {"ok": True, "exe": exe, "size": len(data), "items": items,
            "all_on": all_on, "backup": bak, "experimental": True}


def patch_apply(sel=None, revert=False):
    mod = patch_module()
    if mod is None:
        return {"ok": False, "error": "找不到 chuni_patch.py"}
    exe = find_chusan()
    if not exe:
        return {"ok": False, "need_locate": True, "error": "没找到 chusanApp.exe"}
    backup = exe + mod.BACKUP_SUFFIX
    if revert:
        if not os.path.isfile(backup):
            return {"ok": False, "error": "没有备份文件"}
        shutil.copy2(backup, exe)
        return {"ok": True, "reverted": True, "from": backup}

    with open(exe, "rb") as f:
        data = bytearray(f.read())
    groups = mod.collect(data)
    sel = sel or {}
    done, skipped, missing = [], [], []
    writes = []          # (offset, bytes)
    for idx, (name, hits, _) in enumerate(groups):
        key = KEYS[idx] if idx < len(KEYS) else str(idx)
        want = sel.get(key)
        if not want:
            skipped.append(name)
            continue
        if not hits:
            missing.append(name)
            continue
        if key == "tracks":
            n = int(sel.get("tracks_now") or sel.get("tracks_value") or 6)
            n = max(1, min(99, n))
            off = hits[0][0]
            writes.append((off, n.to_bytes(4, "little")))
            done.append("%s = %d 首" % (name, n))
            continue
        for off, old, new in hits:
            if data[off] == old:
                writes.append((off, bytes([new])))
                done.append(name)
    if missing:
        return {"ok": False, "error": "「%s」定位失败，未改动文件" % "、".join(missing)}
    if not writes:
        return {"ok": True, "changed": 0, "note": "选中的项都已生效"}

    if not os.path.isfile(backup):
        shutil.copy2(exe, backup)
    for off, blob in writes:
        data[off:off + len(blob)] = blob
    with open(exe, "wb") as f:
        f.write(data)
    return {"ok": True, "changed": len(writes), "backup": backup, "applied": done}


def port_busy(port):
    import socket as _s
    with _s.socket(_s.AF_INET, _s.SOCK_STREAM) as sk:
        sk.settimeout(0.4)
        return sk.connect_ex(("127.0.0.1", port)) == 0


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/open"):
            n = int(self.headers.get("Content-Length") or 0)
            payload = json.loads((self.rfile.read(n) if n else b"{}").decode("utf-8"))
            target = payload.get("path") or GAME_BIN
            try:
                os.startfile(target)   # noqa: 只在 Windows 预览服务里用
                self._json({"ok": True, "path": target})
            except Exception as e:
                self._json({"ok": False, "error": str(e)}, 400)
            return
        if self.path.startswith("/api/session"):
            if self.headers.get("X-Rotate"):
                import secrets
                SESSION["paired"] = 0
                SESSION["token"] = ''.join(secrets.choice('0123456789abcdef') for _ in range(16))
            t = SESSION["token"]
            self._json({"ok": True, "token": t, "paired": SESSION.get("paired", 0), "max": 2,
                        "ip": lan_ip(), "port": 8770,
                        "url": "http://%s:8770/pair?k=%s" % (lan_ip(), t)})
            return
        if self.path.startswith("/api/display"):
            cur = display_current()
            q = urllib.parse.urlparse(self.path).query
            qs = urllib.parse.parse_qs(q)
            w = int(qs.get("w", [cur["width"] if cur else 1920])[0])
            h = int(qs.get("h", [cur["height"] if cur else 1080])[0])
            self._json({"ok": True, "current": cur, "modes": display_modes(w, h),
                        "saved": os.path.isfile(DISPLAY_STATE)})
            return
        if self.path.startswith("/api/patch"):
            self._json(patch_status())
            return
        if self.path.startswith("/api/segatools/presets"):
            data = load_presets()
            self._json({"ok": True, "presets": {k: len(v) for k, v in data.items()},
                        "file": _presets_path()})
            return
        if self.path.startswith("/api/segatools"):
            p = find_segatools()
            if not p:
                self._json({"ok": False, "need_locate": True,
                            "hint": "游戏目录里没有 segatools.ini，请手动指定",
                            "game_bin": GAME_BIN}, 404)
                return
            sections, _ = parse_ini(p)
            self._json({"ok": True, "path": p, "sections": sections, "game_bin": GAME_BIN})
            return
        if self.path.startswith("/api/"):
            route = urllib.parse.urlparse(self.path).path
            resp = preview_get(route)
            self._json(resp if resp is not None else _preview_only(route))
            return
        super().do_GET()

    def do_POST(self):
        if self.path.startswith("/api/display"):
            n = int(self.headers.get("Content-Length") or 0)
            payload = json.loads((self.rfile.read(n) if n else b"{}").decode("utf-8"))
            act = payload.get("action")
            if act == "apply":
                display_save()
                ok, msg = display_apply(int(payload.get("w", 1920)),
                                        int(payload.get("h", 1080)),
                                        int(payload.get("hz", 120)))
                self._json({"ok": ok, "msg": msg})
                return
            if act == "restore":
                ok, msg = display_restore()
                self._json({"ok": ok, "msg": msg})
                return
            if act == "save":
                self._json({"ok": True, "saved": display_save()})
                return
            self._json({"ok": False, "error": "未知动作"}, 400)
            return
        if self.path.startswith("/api/patch"):
            n = int(self.headers.get("Content-Length") or 0)
            payload = json.loads((self.rfile.read(n) if n else b"{}").decode("utf-8"))
            if payload.get("action") == "locate":
                p2 = (payload.get("path") or "").strip().strip('"')
                if not p2 or not os.path.isfile(p2):
                    self._json({"ok": False, "error": "这个路径下没有文件"}, 400)
                    return
                with open(CHUSAN_OVERRIDE, "w", encoding="utf-8") as f:
                    f.write(p2)
                self._json({"ok": True, "path": p2})
                return
            self._json(patch_apply(sel=payload.get("sel"), revert=(payload.get("action") == "revert")))
            return
        if self.path.startswith("/api/segatools/locate"):
            n = int(self.headers.get("Content-Length") or 0)
            payload = json.loads((self.rfile.read(n) if n else b"{}").decode("utf-8"))
            p = (payload.get("path") or "").strip().strip('"')
            if not p or not os.path.isfile(p):
                self._json({"ok": False, "error": "这个路径下没有文件"}, 400)
                return
            with open(SEGATOOLS_OVERRIDE, "w", encoding="utf-8") as f:
                f.write(p)
            self._json({"ok": True, "path": p})
            return
        if self.path.startswith("/api/segatools/presets"):
            n = int(self.headers.get("Content-Length") or 0)
            try:
                payload = json.loads((self.rfile.read(n) if n else b"{}").decode("utf-8"))
            except Exception as e:
                self._json({"ok": False, "error": "参数解析失败: %s" % e}, 400)
                return
            action = payload.get("action")
            name = (payload.get("name") or "").strip()
            data = load_presets()
            if action == "save":
                if not name:
                    self._json({"ok": False, "error": "预设名不能为空"}, 400)
                    return
                data[name] = all_values(SEGATOOLS)
                save_presets(data)
                self._json({"ok": True, "saved": name,
                            "presets": {k: len(v) for k, v in data.items()}})
                return
            if action == "apply":
                if name not in data:
                    self._json({"ok": False, "error": "预设不存在"}, 404)
                    return
                applied = save_ini(SEGATOOLS, data[name])
                self._json({"ok": True, "applied": applied, "preset": name,
                            "backup": SEGATOOLS + ".bak"})
                return
            if action == "rename":
                new_name = (payload.get("new") or "").strip()
                if name not in data or not new_name:
                    self._json({"ok": False, "error": "预设不存在或新名为空"}, 400)
                    return
                data[new_name] = data.pop(name)
                save_presets(data)
                self._json({"ok": True, "presets": {k: len(v) for k, v in data.items()}})
                return
            if action == "delete":
                data.pop(name, None)
                save_presets(data)
                self._json({"ok": True, "presets": {k: len(v) for k, v in data.items()}})
                return
            self._json({"ok": False, "error": "未知动作"}, 400)
            return
        if self.path.startswith("/api/segatools"):
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception as e:
                self._json({"ok": False, "error": "参数解析失败: %s" % e}, 400)
                return
            if not os.path.isfile(SEGATOOLS):
                self._json({"ok": False, "error": "找不到 segatools.ini"}, 404)
                return
            if payload.get("restore"):
                bak = SEGATOOLS + ".bak"
                if not os.path.isfile(bak):
                    self._json({"ok": False, "error": "没有备份文件"}, 404)
                    return
                shutil.copy2(bak, SEGATOOLS)
                self._json({"ok": True, "restored": True, "from": bak})
                return
            applied = save_ini(SEGATOOLS, payload.get("changes") or {})
            self._json({"ok": True, "applied": applied,
                        "backup": SEGATOOLS + ".bak",
                        "at": time.strftime("%Y-%m-%d %H:%M:%S")})
            return
        if self.path.startswith("/api/"):
            # 写操作在预览里一律拒绝，但回 200 + preview=true，让前端能给出人话提示
            try:
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
            except Exception:
                pass
            self._json(_preview_only(urllib.parse.urlparse(self.path).path))
            return
        self.send_error(404)

    def log_message(self, fmt, *args):
        sys.stderr.write("  %s\n" % (fmt % args))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    port = int(args[0]) if args else 8899
    if port_busy(port):
        # 已经有一个预览服务在跑：直接把浏览器指过去，不重复启动
        url = "http://127.0.0.1:%d%s?bar" % (port, ENTRY)
        print("端口 %d 已有预览服务在运行" % port)
        print("preview  %s" % url)
        print("换端口启动：preview.cmd 8900")
        try:
            webbrowser.open(url)
        except Exception:
            pass
        return
    ThreadingHTTPServer.allow_reuse_address = False
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = "http://127.0.0.1:%d%s?bar" % (port, ENTRY)
    print("preview  %s" % url)
    print("root     %s" % ROOT)
    print("stop     Ctrl+C")
    if "--open" in sys.argv:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
