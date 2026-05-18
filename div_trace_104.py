#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

# Start from line 2
stack = []

print("Lines 78-140:")
print("=" * 70)

for i in range(78, 141):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            popped = stack.pop()
        else:
            popped = "NOTHING"
    
    if opens or closes:
        print(f"Line {i:3d}: +{len(opens):1d} -{len(closes):1d} = depth {len(stack):1d} | {line.strip()[:45]}")

print(f"\nAfter line 140: {len(stack)} items")
print(f"Stack: {stack}")
