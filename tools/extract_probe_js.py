
import re, io
p = r"X:\AI\DSH\chunithm tools\chunithm-streamkit\web\probe.html"
s = open(p, encoding='utf-8').read()
m = re.search(r'<script>(.*?)</script>', s, re.S)
open(r"X:\AI\DSH\chunithm tools\chunithm-streamkit\build_zig\probe_check.js", 'w', encoding='utf-8').write(m.group(1))
print("script bytes", len(m.group(1)))
print("has weird chars:", any(ord(c) > 0x2E80 for c in re.sub(r'[\u4e00-\u9fff]', '', m.group(1))))
