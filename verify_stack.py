#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

stack = []

# Trace from line 2
for i in range(2, 541):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            stack.pop()
    
    if i >= 520 and i <= 541:
        print(f"Line {i:3d}: depth {len(stack):1d} | {line.strip()[:45]}")
        if i == 528 or i == 536:
            print(f"         Stack: {stack}")

print(f"\nFinal stack: {stack}")
