import io, os, re, sys

HTML = r'X:\AI\DSH\chunithm tools\chunithm-streamkit\web\index.html'
JS = r'X:\AI\DSH\chunithm tools\_archive\legacy-tools\fl_editor.js'

src = io.open(HTML, encoding='utf-8').read()
newjs = io.open(JS, encoding='utf-8').read()

MARK = '  // ================= 自定义布局'
i = src.find(MARK)
if i < 0:
    print('marker not found'); sys.exit(1)

# JS 结束时是 })();
j = src.rfind('})();')
if j < i:
    print('closing not found'); sys.exit(1)
j_end = j + len('})();')

head = src[:i]
tail = src[j_end:]

# 旧 CSS 片段替换为扩展版
old_css = ('  #panel.freelayout .fl { position: absolute; margin: 0 !important; }\n'
           '  #panel.freelayout .fl:hover { outline: 1px dashed rgba(255,255,255,.65); }\n')
new_css = (
    '  #panel.freelayout .fl { position: absolute; margin: 0 !important; }\n'
    '  #panel.freelayout .fl:hover { outline: 1px dashed rgba(255,255,255,.45); }\n'
    '  #panel.freelayout .fl.sel { outline: 1px solid #6aa8ff; }\n'
    '  .flhandle {\n'
    '    position: absolute; right: -5px; bottom: -5px; width: 10px; height: 10px;\n'
    '    background: #6aa8ff; border-radius: 2px; cursor: nwse-resize;\n'
    '  }\n'
    '  .flguide { position: absolute; pointer-events: none; z-index: 60; }\n'
    '  .flguide.v { top: 0; bottom: 0; width: 1px; background: #ff5ad8; }\n'
    '  .flguide.h { left: 0; right: 0; height: 1px; background: #ff5ad8; }\n'
    '  .flcanvas { margin: 6px 0; color: #9aa3c0; }\n'
    '  .flcanvas input { width: 56px; }\n'
    '  .fltip { margin-top: 8px; color: #6b7390; font-size: 11px; }\n'
)
if old_css in head:
    head = head.replace(old_css, new_css)
    print('css patched')
else:
    print('WARN: old css block not found, css unchanged')

out = head + newjs + tail
io.open(HTML, 'w', encoding='utf-8', newline='\n').write(out)
print('written', len(out), 'chars')
