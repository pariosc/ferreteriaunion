#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

stack = []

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
                print(f"Line {i} popped main-card (78)!")
                print(f"  Stack after: {stack}")

print(f"\nFinal stack: {stack}")
