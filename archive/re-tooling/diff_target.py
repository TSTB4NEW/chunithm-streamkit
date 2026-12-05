import pickle, os, struct, ctypes, ctypes.wintypes as wt

SNAP = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'snaps')
a = dict(pickle.load(open(os.path.join(SNAP, 'base.pkl'), 'rb'))['data'])
b = dict(pickle.load(open(os.path.join(SNAP, 'fast.pkl'), 'rb'))['data'])

TARGET = {6, 10, 26}

print('=== 增量正好等于 %s 的地址 ===' % sorted(TARGET))
found = []
for addr, v in b.items():
    old = a.get(addr)
    if old is None:
        continue
    d = v - old
    if d in TARGET:
        found.append((d, addr, old, v))

for d in sorted(TARGET):
    sub = [x for x in found if x[0] == d]
    print('\n--- 增量 %d : %d 个 ---' % (d, len(sub)))
    for _, addr, old, new in sub[:40]:
        print('  0x%08X  %d -> %d' % (addr, old, new))
