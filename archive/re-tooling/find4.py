import re, sys

# 解析 probe_desc.txt 里的 "0xADDR  old -> new  +delta" 行
path = sys.argv[1]
addrs = {}
order = []
for line in open(path, encoding='utf-8', errors='replace'):
    m = re.match(r'\s*(0x[0-9A-Fa-f]{8})\s+(\d+)\s+->\s+(\d+)\s+\+(\d+)', line)
    if m:
        a = int(m.group(1), 16)
        o = int(m.group(2)); n = int(m.group(3)); d = int(m.group(4))
        addrs[a] = (o, n, d)
        order.append(a)

# 找 4 个连续 u32（间隔 4 字节）且都在 [1,100] 增量的簇
seen = set()
print('=== 4-consecutive u32 clusters (delta 1..100) ===')
for a in order:
    if a in seen: continue
    run = [a]
    cur = a
    while True:
        nxt = cur + 4
        if nxt in addrs and 1 <= addrs[nxt][2] <= 100:
            run.append(nxt)
            cur = nxt
        else:
            break
    if len(run) >= 3:
        print(f'\n  cluster (len {len(run)}):')
        for x in run:
            o, n, d = addrs[x]
            print(f'    0x{x:08X}  {o:>8} -> {n:>8}  +{d}')
        seen.update(run)
