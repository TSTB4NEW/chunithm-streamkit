"""静态反汇编 chusanApp.exe 指定 RVA 区域（用于分析判定写入点附近的时机计算）。"""
import sys, struct
import pefile
from capstone import *

EXE = r'X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe'
pe = pefile.PE(EXE, fast_load=True)
IB = pe.OPTIONAL_HEADER.ImageBase
data = open(EXE, 'rb').read()
SECTIONS = [(s.Name.rstrip(b'\x00').decode('latin1'), s.VirtualAddress,
             s.Misc_VirtualSize, s.PointerToRawData, s.SizeOfRawData) for s in pe.sections]


def rva2off(rva):
    for _, va, vsz, ptr, rsz in SECTIONS:
        if va <= rva < va + max(vsz, rsz):
            return ptr + (rva - va)
    return None


def sec_of(rva):
    for n, va, vsz, _, _ in SECTIONS:
        if va <= rva < va + vsz:
            return n
    return None


def dump(rva, length, start_pad=0x40):
    """从 rva 前 start_pad 起反汇编 length 字节。"""
    start = rva - start_pad
    off = rva2off(start)
    buf = data[off:off + length]
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    md.detail = True
    for ins in md.disasm(buf, IB + start):
        mark = ' <<<' if ins.address == IB + rva else ''
        print('  %08X  %-18s %-7s %s%s' % (ins.address, ins.bytes.hex(' '),
                                            ins.mnemonic, ins.op_str, mark))


if __name__ == '__main__':
    rva = int(sys.argv[1], 16) if len(sys.argv) > 1 else 0x7B2E1D
    length = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0x180
    pad = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0x60
    print('ImageBase %08X  rva %08X  section %s' % (IB, rva, sec_of(rva)))
    dump(rva, length, pad)
