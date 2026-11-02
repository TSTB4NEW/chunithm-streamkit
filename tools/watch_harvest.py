#!/usr/bin/env python3
"""watch_harvest.py — 登录过程中连续监测「成绩表」的出现与增长

每 ~5 秒扫一轮，打印：时间 / 记录数 / 有成绩数
用于判断表是「逐步填充」还是「一次性全量」。
"""
import ctypes
import ctypes.wintypes as wt
import struct
import subprocess
import time

k32 = ctypes.WinDLL('kernel32', use_last_error=True)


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
    table = {}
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
            n = len(data) // 4
            if n > 8:
                u = struct.unpack_from('<%dI' % n, data)
                for i in range(n - 4):
                    if (base + i * 4) & 15:
                        continue
                    idv, ptr, notes, sc = u[i], u[i + 1], u[i + 2], u[i + 3]
                    if not (1 <= idv <= 10000):
                        continue
                    if (ptr & 0xFF) > 5 or (ptr & 0xFFFF0000) == 0:
                        continue
                    if not (1 <= notes <= 6000):
                        continue
                    if sc > 1010000 or (sc != 0 and sc < 1000):
                        continue
                    key = (idv, ptr & 0xFF)
                    if key not in table:
                        table[key] = sc
        a = nxt
    scored = sum(1 for v in table.values() if v > 0)
    return len(table), scored


def main():
    t0 = time.time()
    print('watching... (Ctrl+C 停止)', flush=True)
    while time.time() - t0 < 240:
        pid = pid_of()
        if not pid:
            print('%6.1fs  游戏未运行' % (time.time() - t0), flush=True)
            time.sleep(5)
            continue
        h = k32.OpenProcess(0x410, False, pid)
        n, s = scan(h)
        k32.CloseHandle(h)
        print('%6.1fs  记录=%5d  有成绩=%4d' % (time.time() - t0, n, s), flush=True)
        time.sleep(1)


if __name__ == '__main__':
    main()
