#!/usr/bin/env python3
"""Embed each M005 static ELF in an m5 readfile shell payload."""
import base64
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "fs", "payloads")
os.makedirs(OUT, exist_ok=True)
for ctx in ["C01", "C02", "C03", "C04", "C05"]:
    elf = os.path.join(ROOT, "workloads", "build", "CACHE-M005-" + ctx)
    b64 = base64.b64encode(open(elf, "rb").read()).decode()
    text = """#!/bin/sh
echo CACHEFI_M005_START
base64 -d > /tmp/cfi_m005 <<'B64'
%s
B64
chmod +x /tmp/cfi_m005
/tmp/cfi_m005
rc=$?
echo CACHEFI_M005_EXIT=$rc
m5 exit
""" % b64
    with open(os.path.join(OUT, ctx + ".rcS"), "w") as f:
        f.write(text)
    print(ctx, len(text))
