#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

stack = []

print("Lines 330-340 - starting from line 2")
print("=" * 70)

for i in range(2, 341):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            popped = stack.pop()
            if popped == 78 and i >= 330:
                print(f"Line {i}: MAIN-CARD (78) IS CLOSED")
                print(f"  Line: {line.strip()}")
    
    if 330 <= i <= 340:
        print(f"Line {i:3d}: depth {len(stack):1d} | {line.strip()[:40]}")
        if i == 338:
            print(f"  Stack: {stack}")

print(f"\nAfter line 340: {stack}")
