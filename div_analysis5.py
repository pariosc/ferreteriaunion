#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

# Let's specifically trace from line 78 (main-card)
stack = []
print("Starting from line 78 (main-card opens):")
print("=" * 70)

for i, line in enumerate(lines, 1):
    if i < 78:
        continue
    if i > 540:
        break
    
    # Openings
    opens = 0
    for match in re.finditer(r'<div(\b[^>]*)>', line):
        attrs = match.group(1)
        name = attrs[:40] if attrs else "unnamed"
        stack.append((i, name))
        opens += 1
    
    # Closings
    closes = 0
    closes_list = re.findall(r'</div>', line)
    for _ in closes_list:
        if stack:
            popped = stack.pop()
            closes += 1
        else:
            print(f"*** ERROR: Line {i} tries to close but stack is empty! ***")
            print(f"  Line content: {line.strip()[:60]}")
    
    if opens > 0 or closes > 0:
        print(f"Line {i:3d}: +{opens} -{closes} = depth {len(stack)}  |  {line.strip()[:55]}")
        if len(stack) > 5:
            print(f"    Stack top: {stack[-1]}")

print("\n" + "=" * 70)
print("LINES 537-540 DETAIL:")
print("=" * 70)
for i in range(536, 541):
    print(f"Line {i}: {lines[i-1].strip()}")
