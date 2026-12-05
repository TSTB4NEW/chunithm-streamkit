#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""启动器静态自检：不靠截图，直接从代码层面找问题。

检查项
  1. HTML 里的重复 id
  2. JS 引用但 HTML 不存在的 id（删元素后最容易留下的坑）
  3. HTML 里定义但从未被引用的 id（潜在死代码）
  4. 卡片标题区的装饰性小字（.tag / .fname）
  5. CSS 里定义但 HTML 从未使用的类
"""
import re, sys, pathlib

DESIGN = pathlib.Path(__file__).resolve().parent
HTML = (DESIGN / "launcher.html").read_text(encoding="utf-8")
CSS_FILES = ["flat.css", "home.css", "dash.css"]

def strip_comments(s):
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    return s

body = strip_comments(HTML)
script = "\n".join(re.findall(r"<script[^>]*>(.*?)</script>", body, flags=re.S))
markup = re.sub(r"<script[^>]*>.*?</script>", "", body, flags=re.S)
pure_css = "\n".join((DESIGN / f).read_text(encoding="utf-8") for f in CSS_FILES if (DESIGN / f).exists())
pure_css = re.sub(r"/\*.*?\*/", "", pure_css, flags=re.S)

problems = []
warns = []

# 1. 重复 id
ids = re.findall(r'\bid="([^"]+)"', markup)
dups = sorted({i for i in ids if ids.count(i) > 1})
if dups:
    problems.append(("重复 id", dups))

idset = set(ids)

# 2. JS 引用但 HTML 没有
# 只有 document.getElementById / document.querySelector('#x') 读的是启动器自己的 DOM。
# 其它接收者（doc / d / fr.contentDocument）读的是 iframe 里的页面 —— 那边的 id 这里看不见，
# 不能算错（#stack 就在 web/index.html 里，从前这条一直是假红线）。
refs = set()
frame_refs = set()
for acc, rid in re.findall(r"([\w$.]*?)\s*\.\s*getElementById\(\s*['\"]([^'\"]+)['\"]", script):
    (refs if acc == "document" else frame_refs).add(rid)
for acc, rid in re.findall(r"([\w$.]*?)\s*\.\s*querySelector\(\s*['\"]#([\w-]+)['\"]", script):
    (refs if acc == "document" else frame_refs).add(rid)

# 脚本里内联生成的 id 也算存在（如 toast、动态面板）
dynamic = set(re.findall(r'id=["\']([\w-]+)["\']', script))
prefixes = {r[:-1] for r in refs if r.endswith("-")}   # 'pane-' 这种拼接前缀

# 「查了但没用也没判断」才是坑；取回来先 if(x) / !x / x && 再用的，是删元素后留下的安全死代码
assigned = {}
for var, rid in re.findall(r"(\w+)\s*=\s*document\s*\.\s*getElementById\(\s*['\"]([\w-]+)['\"]", script):
    assigned.setdefault(rid, []).append(var)
guarded = set()
for rid, names in assigned.items():
    for var in names:
        v = re.escape(var)
        if re.search(r"if\s*\(\s*!?\s*" + v + r"\b", script) or re.search(r"!\s*" + v + r"\b", script):
            guarded.add(rid)
            break

missing = sorted(r for r in refs
                 if r not in idset and r not in dynamic and r not in guarded
                 and not any(r.startswith(p) for p in prefixes))
if missing:
    problems.append(("JS 引用了不存在的 id", missing))
if frame_refs - idset:
    warns.append(("JS 从 iframe 文档里取的 id（不算错）", sorted(frame_refs - idset)))
if guarded - idset:
    warns.append(("查了但有 null 守卫的死引用", sorted(guarded - idset)))

# 3. 定义了但没人用的 id（只报，不当错误）
used = set(refs) | set(re.findall(r"href=\"#([\w-]+)\"", markup))
unused = sorted(i for i in idset if i not in used and not i.startswith("pg-"))
if unused:
    warns.append(("HTML 里没被引用的 id", unused))

# 4. 标题区装饰小字
deco = re.findall(r'<div class="card-h">.*?<(?:span|em) class="(tag|fname)">([^<]*)<', markup, flags=re.S)
deco = [(c, t.strip()) for c, t in deco]
if deco:
    problems.append(("卡片标题里的装饰小字", [f"{c}: {t}" for c, t in deco]))

# 5. CSS 定义但没用的类
cls_defined = set(re.findall(r"\.([a-zA-Z][\w-]{2,})", pure_css))
cls_used = set()
for m in re.findall(r'class="([^"]+)"', markup):
    cls_used |= {c for c in m.split() if c}
for m in re.findall(r"classList\.(?:add|toggle|remove)\(\s*['\"]([\w-]+)", script):
    cls_used.add(m)
for m in re.findall(r"\.([a-zA-Z][\w-]{2,})", script):
    cls_used.add(m)
# 精确匹配：只认 class="a b c" 里的整词，避免 .dark 命中 .darken 这类误报
cls_used_exact = set()
for m in re.findall(r'class="([^"]+)"', markup):
    cls_used_exact |= {c for c in m.split() if c}
for m in re.findall(r"classList\.(?:add|toggle|remove)\(\s*['\"]([\w-]+)", script):
    cls_used_exact.add(m)
cls_used_exact |= set(re.findall(r"['\"]\.([\w-]+)['\"]", script))
dead = sorted(c for c in cls_defined - cls_used_exact if not c.startswith("pg"))
if dead:
    warns.append(("CSS 里没被使用的类", dead))

# 输出
print("=== 错误 ===")
if not problems:
    print("（无）")
for name, items in problems:
    print(f"[{name}] " + (", ".join(map(str, items)) if isinstance(items, list) else str(items)))
print()
print("=== 提示 ===")
if not warns:
    print("（无）")
for name, items in warns:
    shown = ", ".join(map(str, items[:20]))
    more = f" …共 {len(items)} 个" if len(items) > 20 else ""
    print(f"[{name}] {shown}{more}")

print()
print(f"统计: id {len(idset)} 个 · JS 引用 {len(refs)} 个 · CSS 类 {len(cls_defined)} 个")
sys.exit(1 if problems else 0)
