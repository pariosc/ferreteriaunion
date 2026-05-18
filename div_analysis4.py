#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

print("=" * 70)
print("FULL TRACE FROM LINE 2")
print("=" * 70)

stack = []
for i, line in enumerate(lines, 1):
    if i < 2:
        continue
    
    # Openings
    for match in re.finditer(r'<div(\b[^>]*)>', line):
        attrs = match.group(1)
        name = attrs[:30] if attrs else "unnamed"
        stack.append((i, name))
    
    # Closings
    closes = re.findall(r'</div>', line)
    for _ in closes:
        if stack:
            stack.pop()
    
    if i >= 130 and i <= 140:
        print(f"Line {i}: depth = {len(stack)}")
    if i >= 392 and i <= 395:
        print(f"Line {i}: depth = {len(stack)}")
        if stack:
            print(f"  Stack: {stack}")

print("\n" + "=" * 70)
print("KEY POINTS:")
print("=" * 70)
print(f"After line 78 (main-card opens): {len(stack)}")
print(f"After line 101 (tabs-bar closes): {len(stack)}")
print(f"After line 135 (toolbar closes): {len(stack)}")
print(f"After line 246 (productos tab closes): {len(stack)}")
print(f"After line 393 (alertas tab closes): {len(stack)}")
print(f"After line 537 (movimientos section closes): {len(stack)}")

print("\n" + "=" * 70)
print("EXACTLY WHAT OPENS AND DOESN'T CLOSE")
print("=" * 70)

# What divs are open at line 393?
for i, line in enumerate(lines, 1):
    if i < 2:
        continue
    
    for match in re.finditer(r'<div(\b[^>]*)>', line):
        attrs = match.group(1)
        stack.append((i, attrs[:30] if attrs else "unnamed"))
    
    closes = re.findall(r'</div>', line)
    for _ in closes:
        if stack:
            stack.pop()

print(f"Remaining at end of file: {len(stack)}")
for item in stack:
    print(f"  Line {item[0]}: {item[1]}")
