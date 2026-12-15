#!/usr/bin/env python3
"""Independent sequential oracle for the four ISU 5x3 workload families.

The assembly workloads are deliberately simple; this module re-derives their
architectural result from the source-level algorithm (not by invoking the ELF
or gem5).  Output is a 64-bit hex checksum printed by the workload.
"""
import struct

MASK64 = (1 << 64) - 1
PATTERN = bytes([
    1,0,1,1,0,1,0,0,1,0,1,1,1,0,0,1,
    0,1,1,0,1,0,1,0,1,1,0,0,1,0,1,0,
    1,1,0,1,0,0,1,0,1,0,1,1,0,1,0,0,
    0,1,0,1,1,0,1,1,0,0,1,0,1,1,0,1,
])
ARRAY = [101 + i for i in range(64)]

V2 = bytes([0x0f,0x01,0x23,0x45,0x67,0x89,0xab,0xcd,
            0xef,0x11,0x22,0x33,0x44,0x55,0x66,0x77])
V4 = bytes([0x10,0,0,0, 0x20,0,0,0, 0x30,0,0,0, 0x40,0,0,0])
V5 = bytes([0x02,0,0,0, 0x04,0,0,0, 0x08,0,0,0, 0x10,0,0,0])

def f32(x):
    return struct.unpack('<f', struct.pack('<f', x))[0]

def vec4(x): return struct.unpack('<4f', x)
def pack4(v): return struct.pack('<4f', *v)
def sum_bytes(b): return sum(b) & 0xff

def w01(ctx):
    x = 0
    v = 0x12345678
    for i in range(1024):
        if ctx == 1:
            p = v // 3
            t = (p + 7) & MASK64
            x = (x + t) & MASK64
        elif ctx == 2:
            p = (v * 3) & MASK64
            t = (p + 7) & MASK64
            x = (x + t) & MASK64
        elif ctx == 3:
            x = (x + v) & MASK64
        elif ctx == 4:
            p = v // 3
            t = (p + 7) & MASK64
            a = (t + x) & MASK64
            e = a ^ v
            x = (e + 1) & MASK64
        else:
            if PATTERN[i & 63] == 0:
                p = v // 3
                t = (p + 7) & MASK64
                x = (x + t) & MASK64
            else:
                x = (x + 1) & MASK64
        v = (v + 1) & MASK64
    return x

def w02(ctx):
    x = 0
    a = vec4(V4)
    b = vec4(V5)
    for i in range(1024):
        if ctx in (1,3,4,5):
            if ctx == 5 and PATTERN[i & 63] != 0:
                x = (x + sum_bytes(V2)) & MASK64
                continue
            v1 = pack4([f32(a[j] / b[j]) for j in range(4)])
        elif ctx == 2:
            ia = struct.unpack('<4I', V4)
            ib = struct.unpack('<4I', V5)
            v1 = struct.pack('<4I', *[(ia[j] * ib[j]) & 0xffffffff
                                      for j in range(4)])
        if ctx == 1:
            v0 = bytes(x ^ y for x, y in zip(v1, V2))
        elif ctx == 2:
            v0 = bytes(x ^ y for x, y in zip(v1, V2))
        elif ctx == 3:
            v0 = bytes(16)
            x = (x + sum_bytes(V2)) & MASK64
            continue
        elif ctx == 4:
            v0 = bytes(x ^ y for x, y in zip(v1, V2))
            v0 = bytes(x ^ y for x, y in zip(v0, V4))
        else:
            v0 = bytes(x ^ y for x, y in zip(v1, V2))
        x = (x + sum_bytes(v0)) & MASK64
    return x

def w03(ctx):
    x = 0
    for i in range(1024):
        off = (i & 63) * 4
        val = ARRAY[i & 63]
        if ctx in (1,2):
            x = (x + val) & MASK64
        elif ctx == 3:
            x = (x + off) & MASK64
        elif ctx == 4:
            a = (val + x) & MASK64
            x = a ^ off
        else:
            if PATTERN[i & 63] == 0:
                x = (x + val) & MASK64
            else:
                x = (x + 1) & MASK64
    return x

def w04(ctx):
    x = 0
    for i in range(1024):
        if ctx == 1:
            x = (x + 18) & MASK64
        elif ctx == 2:
            x = (x + 6) & MASK64
        elif ctx == 3:
            x = (x + 11) & MASK64
        elif ctx == 4:
            a = (18 + 11) & MASK64
            e = a ^ 17
            x = (x + e) & MASK64
        else:
            if PATTERN[i & 63] == 0:
                x = (x + 18) & MASK64
            else:
                x = (x + 1) & MASK64
    return x

FUNCS = {'W01': w01, 'W02': w02, 'W03': w03, 'W04': w04}

def expected(model, ctx):
    return FUNCS[model](ctx)

if __name__ == '__main__':
    import sys
    model = sys.argv[1].upper()
    ctx = int(sys.argv[2])
    print(f'{expected(model, ctx):016X}')
