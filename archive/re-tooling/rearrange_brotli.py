import os, shutil

BASE = r'X:\AI\DSH\chunithm tools\chunithm-streamkit\third_party\brotli'
DEC = ['bit_reader.c', 'bit_reader.h', 'decode.c', 'huffman.c', 'huffman.h', 'prefix.h', 'state.c', 'state.h']
COMMON = ['constants.c', 'constants.h', 'context.c', 'context.h', 'dictionary.c',
          'dictionary.h', 'platform.h', 'transform.c', 'transform.h', 'version.h']
INC = {'brotli_decode.h': 'decode.h', 'brotli_port.h': 'port.h', 'brotli_types.h': 'types.h'}

for d in ('dec', 'common', os.path.join('include', 'brotli')):
    os.makedirs(os.path.join(BASE, d), exist_ok=True)

for f in DEC:
    src = os.path.join(BASE, f)
    if os.path.isfile(src):
        shutil.move(src, os.path.join(BASE, 'dec', f))
for f in COMMON:
    src = os.path.join(BASE, f)
    if os.path.isfile(src):
        shutil.move(src, os.path.join(BASE, 'common', f))
for old, new in INC.items():
    src = os.path.join(BASE, old)
    if os.path.isfile(src):
        shutil.move(src, os.path.join(BASE, 'include', 'brotli', new))

for root, _, files in os.walk(BASE):
    for f in sorted(files):
        p = os.path.join(root, f)
        print('%-40s %7d' % (p[len(BASE):], os.path.getsize(p)))
