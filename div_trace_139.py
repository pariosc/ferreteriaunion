#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

# Start fresh from line 2
stack = []

print("Lines 135-230:")
print("=" * 70)

for i in range(135, 231):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    print(f"Line {i:3d}: +{len(opens):1d} -{len(closes):1d} = depth {len(stack):1d} | {line.strip()[:40]}")
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            stack.pop()
        else:
            print(f"         ERROR at line {i}")

print(f"\nAfter line 230: {len(stack)} items")
print(f"Stack: {stack}")
