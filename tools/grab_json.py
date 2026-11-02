#!/usr/bin/env python3
"""grab_json.py — 登录期间从内存里抓服务器的成绩 JSON

搜索标记 "userMusicDetailList"，找到后把周围缓冲区 dump 出来，
尽量解析出完整的 userMusicDetailList（musicId/level/scoreMax...）。

用法：先运行本脚本，再启动游戏并完成登录。抓到会自动保存。
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import subprocess
import sys
import time

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
MARK = b'userMusicDetailList'
OUT_RAW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.tmp_apiresp.bin')
OUT_JSON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.tmp_apiresp.json')


class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD), ('PartitionId', wt.WORD), ('_pad', wt.WORD),
                ('RegionSize', ctypes.c_size_t), ('State', wt.DWORD),
                ('Protect', wt.DWORD), ('Type', wt.DWORD)]


k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]


def pid_of():
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq chusanApp.exe', '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True, encoding='gbk', errors='replace').stdout
    rows = [l for l in out.splitlines() if 'chusanApp' in l]
    return int([x.strip('"') for x in rows[0].split('","')][1]) if rows else None


def rd(h, addr, size):
    buf = ctypes.create_string_buffer(size)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, ctypes.c_size_t(size), ctypes.byref(got))
    return buf.raw[:got.value] if ok else b''


def scan(h):
    """返回所有命中位置 [(addr, region_base, region_size)]"""
    hits = []
    m = MBI()
    a = 0x10000
    while a < 0x7FFF0000:
        if not k32.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(m), ctypes.sizeof(m)):
            a += 0x1000
            continue
        base = m.BaseAddress or 0
        size = m.RegionSize or 0
        nxt = base + size if size else a + 0x1000
        if (m.State == 0x1000 and 0 < size <= (64 << 20) and m.Type == 0x20000
                and (m.Protect & 0xFF) in (0x04, 0x40, 0x08, 0x80)):
            data = rd(h, base, size)
            i = 0
            while True:
                q = data.find(MARK, i)
                if q < 0:
                    break
                i = q + 1
                hits.append((base + q, base, size))
        a = nxt
    return hits


def try_extract(h, addr, base, size):
    """从命中位置向两侧找完整 JSON 对象"""
    start = max(base, addr - 0x100000)
    span = min(size - (start - base), 0x200000)
    data = rd(h, start, span)
    if not data:
        return None
    pos = data.find(MARK)
    if pos < 0:
        return None
    # 向前找最近的 '{"'
    open_pos = data.rfind(b'{"', 0, pos)
    if open_pos < 0:
        open_pos = max(0, pos - 64)
    # 向后做括号配平
    depth = 0
    end = None
    for i in range(open_pos, len(data)):
        c = data[i:i + 1]
        if c == b'{':
            depth += 1
        elif c == b'}':
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    if not end:
        return None
    blob = data[open_pos:end]
    return blob


def main():
    print('watching for chusanApp.exe ...', flush=True)
    best = None
    waited = 0
    while waited < 300:
        pid = pid_of()
        if not pid:
            time.sleep(2)
            waited += 2
            continue
        h = k32.OpenProcess(0x410, False, pid)
        hits = scan(h)
        if hits:
            print('marker found: %d locations' % len(hits), flush=True)
            for addr, base, size in hits:
                blob = try_extract(h, addr, base, size)
                if not blob:
                    continue
                open(OUT_RAW, 'wb').write(blob)
                txt = blob.decode('utf-8', errors='replace')
                m = re.search(r'"userMusicDetailList"\s*:\s*\[', txt)
                cnt = txt.count('"musicId"')
                print('  blob @0x%08X  %d bytes  musicId x%d' % (addr, len(blob), cnt), flush=True)
                try:
                    obj = json.loads(txt)
                    lst = obj.get('userMusicDetailList') or []
                    print('  parsed OK: %d entries' % len(lst), flush=True)
                    if not best or len(lst) > best:
                        best = len(lst)
                        json.dump(obj, open(OUT_JSON, 'w', encoding='utf-8'), ensure_ascii=False)
                        print('  saved -> %s' % OUT_JSON, flush=True)
                except Exception as e:
                    print('  parse failed: %s' % e, flush=True)
            if best and best >= 1000:
                print('DONE: %d entries' % best, flush=True)
                return 0
        k32.CloseHandle(h)
        time.sleep(2)
        waited += 2
    print('timeout, best=%s' % best, flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
