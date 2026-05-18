#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

stack = []

for i, line in enumerate(lines, 1):
    if i < 78 or i > 340:
        continue
    
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            popped = stack.pop()
            if popped == 78:
                print(f"Line {i}: main-card (opened at 78) closes")
                print(f"  Line content: {line.strip()[:60]}")

print(f"\nAfter line 340, stack: {len(stack)} items")
print("Stack should only have: [(2, 'inv-page')]")
