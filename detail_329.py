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
    
    old_stack = stack.copy()
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            stack.pop()
    
    if 324 <= i <= 330:
        print(f"Line {i}: {line.strip()[:35]}")
        print(f"  Opens: {len(opens)}, Closes: {len(closes)}")
        print(f"  Stack before: {old_stack}")
        print(f"  Stack after:  {stack}")
