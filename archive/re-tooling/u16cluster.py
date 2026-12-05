import ctypes, ctypes.wintypes as wt, sys, os, time
import numpy as np

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1]); sec = float(sys.argv[2]) if len(sys.argv)>2 else 8
h = k32.OpenProcess(0x0010|0x0400, False, pid)
print('open', h, k32.GetLastError(), flush=True)
def read(a,s):
    b=ctypes.create_string_buffer(s); n=ctypes.c_size_t(0)
    k32.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

class MBI(ctypes.Structure):
    _fields_=[("BaseAddress",wt.LPVOID),("AllocationBase",wt.LPVOID),("AllocationProtect",wt.DWORD),
              ("RegionSize",ctypes.c_size_t),("State",wt.DWORD),("Protect",wt.DWORD),("Type",wt.DWORD)]

regs=[]; a=0
while a<0x7FFF0000:
    m=MBI()
    if k32.VirtualQueryEx(h,wt.LPVOID(a),ctypes.byref(m),ctypes.sizeof(m))==0: a+=0x1000; continue
    b=ctypes.cast(m.BaseAddress,ctypes.c_void_p).value or 0; s=m.RegionSize; pr=m.Protect&0xFF
    nxt=b+s if s else a+0x1000
    if m.State==0x1000 and s and pr in (0x04,0x40,0x80) and not (m.Protect&0x100): regs.append((b,s))
    a=nxt if nxt>a else a+0x1000

def collect():
    aa=[]; vv=[]
    for b,s in regs:
        d=read(b,s)
        if not d: continue
        arr=np.frombuffer(d,dtype='<u2',count=len(d)//2)
        ix=np.nonzero((arr>=1)&(arr<=5000))[0]
        if ix.size:
            aa.append((b+(ix.astype(np.uint32)<<1)).astype(np.uint32)); vv.append(arr[ix].astype(np.uint32))
    if aa: return np.concatenate(aa), np.concatenate(vv)
    return np.array([],dtype=np.uint32), np.array([],dtype=np.uint32)

print('snapshot A...', flush=True)
a1,v1=collect(); o=np.argsort(a1,kind='stable'); a1=a1[o]; v1=v1[o]
print(f'A={len(a1)} wait {sec}s', flush=True); time.sleep(sec)
print('snapshot B + diff...', flush=True)
ca=[]; co=[]; cn=[]
for b,s in regs:
    d=read(b,s)
    if not d: continue
    arr=np.frombuffer(d,dtype='<u2',count=len(d)//2)
    ix=np.nonzero((arr>=1)&(arr<=5000))[0]
    if not ix.size: continue
    ab=(b+(ix.astype(np.uint32)<<1)).astype(np.uint32); vb=arr[ix].astype(np.uint32)
    pos=np.searchsorted(a1,ab); valid=pos<len(a1)
    if not valid.any(): continue
    pc=np.clip(pos,0,len(a1)-1); mt=valid&(a1[pc]==ab)
    if not mt.any(): continue
    old=v1[pc[mt]].astype(np.int64); new=vb[mt].astype(np.int64); dl=new-old
    gd=(dl>=1)&(dl<=60)
    if gd.any():
        gi=np.nonzero(gd)[0]; ca.append(ab[mt][gi]); co.append(old[gi]); cn.append(new[gi])
ca=np.concatenate(ca); co=np.concatenate(co); cn=np.concatenate(cn); cd=cn-co
print(f'changed {len(ca)} (delta 1..60)', flush=True)
# 找 4 个相邻（间距<=8字节）的簇
sa=np.sort(ca); g=np.diff(sa)
print('=== clusters of >=4 nearby u16 ===', flush=True)
start=0; found=0
for i,x in enumerate(g):
    if x>8:
        if i-start+1>=4:
            print('  '+'  '.join(f'0x{t:08X}' for t in sa[start:i+1]), flush=True); found+=1
        start=i+1
if len(sa)-start>=4:
    print('  '+'  '.join(f'0x{t:08X}' for t in sa[start:]), flush=True); found+=1
if found==0:
    print('  (none)', flush=True)
k32.CloseHandle(h)
