#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

# Start from line 2
stack = []

print("Lines 530-542:")
print("=" * 60)

for i in range(530, 543):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    print(f"\nLine {i}: {line.strip()[:60]}")
    print(f"  Opens: {len(opens)} | Closes: {len(closes)}")
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            popped = stack.pop()
            print(f"    Closed line {popped}")
        else:
            print(f"    ERROR: Nothing to close!")

print(f"\n\nAfter line 542:")
print(f"Stack depth: {len(stack)}")
print(f"Stack: {stack}")
print("\nExpected stack: [2, 78] (inv-page, main-card)")
