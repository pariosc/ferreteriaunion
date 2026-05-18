#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

stack = []

print("Lines 2-140:")
print("=" * 70)

for i in range(2, 141):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            stack.pop()
        else:
            print(f"ERROR at line {i}: stack underflow with content: {line.strip()[:40]}")

print(f"After line 140: {len(stack)} items")
print(f"Stack: {stack}")
print("\nThis SHOULD be: [2, 78] (inv-page, main-card)")
