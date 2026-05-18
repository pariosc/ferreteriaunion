#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

# What opens at lines 2-78 and is NOT closed by line 528?
# These should still be open at line 528

stack_at_78 = []
stack_at_528 = []

# After line 78
for i in range(2, 79):
    line = lines[i-1]
    for _ in re.findall(r'<div\b[^>]*>', line):
        stack_at_78.append(i)
    for _ in re.findall(r'</div>', line):
        if stack_at_78:
            stack_at_78.pop()

print(f"After line 78, stack: {stack_at_78}")

# After line 528
for i in range(2, 529):
    line = lines[i-1]
    for _ in re.findall(r'<div\b[^>]*>', line):
        stack_at_528.append(i)
    for _ in re.findall(r'</div>', line):
        if stack_at_528:
            stack_at_528.pop()

print(f"After line 528, stack: {stack_at_528}")

print("\n" + "=" * 70)
print("Checking where main-card (78) was closed:")
print("=" * 70)

# Find where line 78 item was popped
stack = []
for i in range(2, 541):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            popped = stack.pop()
            if popped == 78:
                print(f"Line {i}: main-card (78) was closed")
                print(f"  Content: {lines[i-1].strip()}")
                break
