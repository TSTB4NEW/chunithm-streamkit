
import os, glob
needle = b'NUM_jctirical'
roots = [r"X:\Game\Chunithm\SDHD - MATE"]
found=[]
scanned=0
for root in roots:
    for dirpath, dirnames, filenames in os.walk(root):
        # skip huge asset dirs early
        for fn in filenames:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in ('.exe','.dll','.asi','.ini','.txt','.xml','.json','.bin','.dat','.cfg','.lay','.conf'):
                continue
            p = os.path.join(dirpath, fn)
            try:
                sz = os.path.getsize(p)
                if sz > 40*1024*1024: continue
                b = open(p,'rb').read()
                scanned += 1
                if needle in b:
                    found.append((p, sz, b.find(needle)))
            except Exception as ex:
                pass
print("scanned", scanned, "found", len(found))
for p, sz, off in found[:40]:
    print("%10d  @%08X  %s" % (sz, off, p))
