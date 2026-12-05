import struct

# 0xDB0648: 89 46 60      mov [esi+0x60], eax   (3 bytes)
# 0xDB064B: E8 53 99 69 FF  call rel32            (5 bytes)
call_at = 0xDB064B
rel = struct.unpack('<i', bytes.fromhex('539969FF'))[0]
nxt = call_at + 5
print(f'call target = 0x{(nxt + rel) & 0xFFFFFFFF:X}')
print(f'back addr   = 0x{nxt:X}')
print(f'rva         = 0x{0xDB0648 - 0x400000:X}')
