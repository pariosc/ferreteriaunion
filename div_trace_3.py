#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

stack = []

print("Lines 2-80:")
print("=" * 70)

for i in range(2, 81):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            stack.pop()
        else:
            print(f"ERROR at line {i}: stack underflow")

    if i == 75:
        print(f"After line 75 (kpi-row closes): depth = {len(stack)}")
        print(f"Stack: {stack}")
    if i == 79:
        print(f"After line 79 (before tabs): depth = {len(stack)}")
        print(f"Stack: {stack}")
    if i == 101:
        print(f"After line 101 (tabs-bar closes): depth = {len(stack)}")
        print(f"Stack: {stack}")

print(f"\nFinal: {len(stack)} items")
print(f"Stack: {stack}")
