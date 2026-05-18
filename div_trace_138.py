#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

# Start from line 2
stack = []

print("Tracing from line 2 to 250:")
print("=" * 70)

for i in range(2, 251):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            stack.pop()
    
    # Print key points
    if i == 138:  # productos tab opens
        print(f"Line {i}: productos tab opens -> depth {len(stack)}")
    if i == 246:  # before stock tab
        print(f"Line {i}: before stock tab -> depth {len(stack)}")
        print(f"  Stack: {stack}")

print(f"\nAfter line 250: {len(stack)} items")
print(f"Stack: {stack}")
print("\nExpected: [2, 78] (inv-page, main-card)")
