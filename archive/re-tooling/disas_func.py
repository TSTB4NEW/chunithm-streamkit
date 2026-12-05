"""定位 chusanApp.exe 中某个 RVA 所属函数起点并完整反汇编该函数。"""
import sys
import pefile
from capstone import *

EXE = r'X:\Game\Chunithm\SDHD - MATE\bin\chusanApp.exe'
pe = pefile.PE(EXE, fast_load=True)
IB = pe.OPTIONAL_HEADER.ImageBase
data = open(EXE, 'rb').read()
SEC = [(s.Name.rstrip(b'\x00').decode('latin1'), s.VirtualAddress,
        s.Misc_VirtualSize, s.PointerToRawData, s.SizeOfRawData) for s in pe.sections]


def rva2off(rva):
    for _, va, vsz, ptr, rsz in SEC:
        if va <= rva < va + max(vsz, rsz):
            return ptr + (rva - va)
    return None


def find_start(rva, back=0x4000):
    off = rva2off(rva)
    lo = max(0, off - back)
    # 向后找最近的 0xCC 填充（>=2 个）
    for i in range(off - 1, lo, -1):
        if data[i] == 0xCC and data[i - 1] == 0xCC:
            j = i
            while j < off and data[j] == 0xCC:
                j += 1
            return rva + (j - off)
    return None


def disas(start_rva, max_bytes=0x2000, stop_at_ret=True):
    off = rva2off(start_rva)
    buf = data[off:off + max_bytes]
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    md.detail = True
    out = []
    for ins in md.disasm(buf, IB + start_rva):
        out.append(ins)
        if stop_at_ret and ins.mnemonic == 'ret':
            break
    return out


if __name__ == '__main__':
    rva = int(sys.argv[1], 16) if len(sys.argv) > 1 else 0x7B2E1D
    start = find_start(rva)
    print('target RVA %08X -> function start %s' % (rva, '%08X' % start if start else '?'))
    if start is None:
        sys.exit(1)
    ins_list = disas(start)
    for ins in ins_list:
        mark = ' <<<' if ins.address == IB + rva else ''
        print('%08X  %-18s %-7s %s%s' % (ins.address, ins.bytes.hex(' '),
                                         ins.mnemonic, ins.op_str, mark))
