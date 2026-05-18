#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

stack = []

# Trace from line 2 to 340
for i in range(2, 341):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            popped = stack.pop()
    
    if 325 <= i <= 340:
        print(f"Line {i:3d}: depth {len(stack):1d} | {line.strip()[:35]}")
        if popped := (len(closes) > 0):
            pass

print(f"\nStack after line 340: {stack}")
