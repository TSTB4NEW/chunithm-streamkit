
p = r"X:\AI\DSH\chunithm tools\chunithm-streamkit\build_zig\chunithm_streamkit.asi"
b = open(p,'rb').read()
for pat in (b'0.2.1', b'0.2.0', b'plugin build', b'score_cur hook', b'score disp'):
    i = b.find(pat)
    print("%-16s %s" % (pat.decode(), ("@%X" % i) if i>=0 else "-"))
