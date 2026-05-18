#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

print("=" * 70)
print("CHECKING FOR UNCLOSED DIVS FROM TABS-BAR AREA (81-395)")
print("=" * 70)

# Track what should be open from line 78 onwards
stack = []

for i, line in enumerate(lines, 1):
    if i < 78 or i > 395:
        continue
    
    # Find all div openings
    for match in re.finditer(r'<div(\b[^>]*)>', line):
        attrs = match.group(1)
        name = attrs[:50] if attrs else "unnamed"
        stack.append((i, name))
    
    # Find all div closings
    closes = re.findall(r'</div>', line)
    for _ in closes:
        if stack:
            opened = stack.pop()

print(f"At end of line 395, stack should be at depth: {len(stack)}")
print("Remaining open divs that should close after movimientos section:")
for item in stack:
    print(f"  Line {item[0]}: {item[1]}")

print("\n" + "=" * 70)
print("LINES 78-135 STRUCTURE (between main-card and first tab)")
print("=" * 70)

# Look more specifically at what's between main-card and tabs
stack = []
for i, line in enumerate(lines, 1):
    if i < 78 or i > 135:
        continue
    
    # Find all div openings
    for match in re.finditer(r'<div(\b[^>]*)>', line):
        attrs = match.group(1)
        name = attrs[:50] if attrs else "unnamed"
        stack.append((i, name))
        print(f"Line {i:3d} OPEN:  <div{attrs[:40]}...>")
    
    # Find all div closings
    closes = re.findall(r'</div>', line)
    for _ in closes:
        if stack:
            opened = stack.pop()
            print(f"Line {i:3d} CLOSE: </div>  (was {opened[0]})")

print(f"\nStack at line 135: {len(stack)} items")

print("\n" + "=" * 70)
print("EXACT CLOSING SEQUENCE AT LINES 537-540")
print("=" * 70)

# Let's trace from line 78
stack = []
for i, line in enumerate(lines, 1):
    if i < 78:
        continue
    
    # Openings
    for match in re.finditer(r'<div(\b[^>]*)>', line):
        attrs = match.group(1)
        stack.append((i, attrs[:40] if attrs else ""))
    
    # Closings
    closes = re.findall(r'</div>', line)
    for _ in closes:
        if stack:
            stack.pop()
    
    if i >= 536:
        print(f"After line {i}: stack depth = {len(stack)}")
        if stack:
            print(f"  Top: {stack[-1]}")
