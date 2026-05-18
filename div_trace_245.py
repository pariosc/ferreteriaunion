#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

stack = []

print("Lines 245-340 (stock tab section):")
print("=" * 70)

for i in range(245, 341):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    print(f"Line {i:3d}: +{len(opens):1d} -{len(closes):1d} = depth {len(stack):1d} | {line.strip()[:45]}")
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            stack.pop()
        else:
            print(f"         ERROR: stack underflow at line {i}")

print(f"\nFinal stack: {stack}")
print("Expected: [2, 78] (inv-page and main-card)")
