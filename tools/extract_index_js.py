
import re
p = r"X:\AI\DSH\chunithm tools\chunithm-streamkit\web\index.html"
s = open(p, encoding='utf-8').read()
blocks = re.findall(r'<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>', s, re.S)
hit = [b for b in blocks if 'function scorePair' in b]
print("script blocks", len(blocks), "with scorePair", len(hit))
open(r"X:\AI\DSH\chunithm tools\chunithm-streamkit\build_zig\index_check.js", 'w', encoding='utf-8').write(hit[0])
print("bytes", len(hit[0]))
