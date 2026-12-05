import pickle, os, collections

SNAP = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'snaps')
a = dict(pickle.load(open(os.path.join(SNAP, 'base.pkl'), 'rb'))['data'])
b = dict(pickle.load(open(os.path.join(SNAP, 'fast.pkl'), 'rb'))['data'])

grown = []
for addr, v in b.items():
    old = a.get(addr)
    if old is not None and v > old:
        grown.append((v - old, addr, old, v))

print('总增长项:', len(grown))

# 增量分布
c = collections.Counter(d for d, _, _, _ in grown)
print('\n=== 增量出现次数（前 25）===')
for inc, n in c.most_common(25):
    print('  增量 %-6d 出现 %d 次' % (inc, n))

# 小增量（1~40）且旧值也小（说明是干净计数器，不是累加器）
print('\n=== 小增量 1~40，旧值 < 1000 ===')
cand = [(d, addr, old, new) for d, addr, old, new in grown
        if 1 <= d <= 40 and old < 1000]
cand.sort()
for d, addr, old, new in cand[:80]:
    print('  +%-3d  0x%08X  %d -> %d' % (d, addr, old, new))
print('  共', len(cand), '个')
