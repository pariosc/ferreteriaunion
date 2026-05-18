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
    
    print(f"\n=== Line {i}: {line.strip()[:40]} ===")
    print(f"Opens: {opens}")
    print(f"Closes: {closes}")
    print(f"Stack before: {stack}")
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            popped = stack.pop()
            print(f"Popped: {popped}")
    
    print(f"Stack after: {stack}")

    if i >= 336:
        break
