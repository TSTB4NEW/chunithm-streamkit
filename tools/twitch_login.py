#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Twitch 设备码登录助手（不需要启动游戏）。

用法:
    python tools\twitch_login.py                  # 读 ini 里的 [twitch] client_id
    python tools\twitch_login.py <client_id>      # 直接给 client_id

流程:
    1. 向 Twitch 要一个 8 位验证码
    2. 你在浏览器打开 twitch.tv/activate 输入
    3. 脚本轮询到 token 后，自动写回 ini（oauth / channel / owner）
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

INI = r"X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\chunithm_streamkit.ini"
SCOPES = "chat:read chat:edit"


def http(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def read_ini(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().splitlines()
    except OSError:
        return []


def ini_get(lines, sec, key):
    cur = None
    for ln in lines:
        s = ln.strip()
        if s.startswith("[") and s.endswith("]"):
            cur = s[1:-1].strip().lower()
            continue
        if cur == sec.lower() and "=" in s and not s.startswith(";"):
            k, v = s.split("=", 1)
            if k.strip().lower() == key.lower():
                return v.strip()
    return ""


def ini_set(lines, sec, key, val):
    cur = None
    out = []
    done = False
    has_sec = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("[") and s.endswith("]"):
            if cur == sec.lower() and not done:
                pass
            cur = s[1:-1].strip().lower()
            if cur == sec.lower():
                has_sec = True
            out.append(ln)
            continue
        if cur == sec.lower() and "=" in s and not s.startswith(";"):
            k = s.split("=", 1)[0].strip()
            if k.lower() == key.lower() and not done:
                out.append(k + "=" + val)
                done = True
                continue
        out.append(ln)
    if not done:
        if not has_sec:
            out.append("")
            out.append("[" + sec + "]")
        out.append(key + "=" + val)
    return out


def main():
    client_id = sys.argv[1].strip() if len(sys.argv) > 1 else ""
    lines = read_ini(INI)
    if not client_id:
        client_id = ini_get(lines, "twitch", "client_id")
    if not client_id:
        print("[x] 还没有 client_id。")
        print("    1) 打开 https://dev.twitch.tv/console/apps -> 注册应用")
        print("    2) 拿到 Client ID 后，填到 ini 的 [twitch] client_id=")
        print("    3) 再跑一次本脚本")
        return 2

    q = urllib.parse.urlencode({"client_id": client_id, "scopes": SCOPES})
    st, body = http("https://id.twitch.tv/oauth2/device?" + q, data=b"")
    try:
        d = json.loads(body)
    except Exception:
        print("[x] 设备码请求失败:", st, body[:200])
        return 1
    code = d.get("user_code")
    dev = d.get("device_code")
    if not code or not dev:
        print("[x] 没拿到验证码:", body[:200])
        return 1

    print()
    print("  ============================================")
    print("   在浏览器打开:  https://www.twitch.tv/activate")
    print("   输入这个码:    " + code)
    print("  ============================================")
    print()
    print("  等待授权中（最多 5 分钟，Ctrl+C 可取消）...")

    interval = int(d.get("interval", 5))
    deadline = time.time() + 300
    token = None
    while time.time() < deadline:
        time.sleep(interval)
        q2 = urllib.parse.urlencode({
            "client_id": client_id,
            "scopes": SCOPES,
            "device_code": dev,
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        })
        st, body = http("https://id.twitch.tv/oauth2/token?" + q2, data=b"")
        try:
            t = json.loads(body)
        except Exception:
            continue
        if st == 200 and t.get("access_token"):
            token = t
            break
        msg = t.get("message", "")
        if msg == "slow_down":
            interval += 5
        elif msg == "expired_token":
            print("[x] 验证码过期，重新运行本脚本")
            return 1
        elif msg and msg != "authorization_pending":
            print("[x] 授权失败:", msg)
            return 1

    if not token:
        print("[x] 超时，没有拿到 token")
        return 1

    acc = token["access_token"]
    st, body = http("https://api.twitch.tv/helix/users", headers={
        "Authorization": "Bearer " + acc,
        "Client-Id": client_id,
    })
    login = ""
    if st == 200:
        try:
            u = json.loads(body)["data"][0]
            login = u.get("login", "")
        except Exception:
            pass

    lines = ini_set(lines, "twitch", "oauth", acc)
    if login:
        if not ini_get(lines, "twitch", "channel"):
            lines = ini_set(lines, "twitch", "channel", login)
        if not ini_get(lines, "twitch", "owner"):
            lines = ini_set(lines, "twitch", "owner", login)
    with open(INI, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    print()
    print("  [OK] 登录成功" + (("： " + login) if login else ""))
    print("  token 已写入 " + INI)
    if login:
        print("  channel / owner 也自动填好了（原来为空时才会写）")
    print("  重启游戏即可生效。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已取消")
        sys.exit(1)
