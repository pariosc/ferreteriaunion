#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

# Start from line 2 to get full context
stack = []

print("Starting from line 2:")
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
    
    if i >= 330 and i <= 340:
        print(f"Line {i}: depth={len(stack)} | {line.strip()[:50]}")
        if stack:
            print(f"  Stack: {stack}")

print(f"\nAfter line 340: {len(stack)} items")
print(f"Stack: {stack}")
print("\nExpected: [(2, 'inv-page')]")
