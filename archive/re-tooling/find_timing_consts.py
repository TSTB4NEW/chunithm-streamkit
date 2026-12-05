"""在 chusanApp.exe 中查找判定时机相关浮点常量及其代码引用。"""
import struct, sys
import pefile
from capstone import *

EXE = r'X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe'
pe = pefile.PE(EXE, fast_load=True)
IB = pe.OPTIONAL_HEADER.ImageBase
data = open(EXE, 'rb').read()
SEC = {s.Name.rstrip(b'\x00').decode('latin1'): s for s in pe.sections}


def sec_off(name, rva_off=0):
    s = SEC[name]
    return s.PointerToRawData + rva_off, s


def rva_of(name, fileoff):
    s = SEC[name]
    return s.VirtualAddress + (fileoff - s.PointerToRawData)


# 1) 常见毫秒判定窗口常量
CANDS = [16.6667, 16.666, 33.3333, 33.333, 50.0, 66.6667, 66.666, 100.0,
         150.0, 120.0, 80.0, 41.6667, 25.0, 8.3333, 33.0, 20.0, 16.0, 66.0]
for nm in ('.rdata', '.data'):
    s = SEC[nm]
    blob = data[s.PointerToRawData:s.PointerToRawData + s.SizeOfRawData]
    print('== %s ==' % nm)
    for c in CANDS:
        pat = struct.pack('<f', c)
        pos = 0
        out = []
        while True:
            i = blob.find(pat, pos)
            if i < 0:
                break
            out.append(s.VirtualAddress + i)
            pos = i + 1
        if out:
            print('  %.4f -> %s' % (c, ', '.join('%08X' % (IB + a) for a in out[:6])))
