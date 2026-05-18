#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

stack = []

print("Tracing lines 330-340:")
print("=" * 70)

for i in range(330, 341):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    for _ in opens:
        stack.append(i)
    
    for _ in closes:
        if stack:
            popped = stack.pop()
            print(f"Line {i}: Close -> was opened at line {popped}")
    
    if opens:
        print(f"Line {i}: Opens: {len(opens)} -> stack depth = {len(stack)}")
        print(f"  Stack: {stack}")

print(f"\nAfter line 340: {len(stack)} items in stack")
print(f"Stack: {stack}")
