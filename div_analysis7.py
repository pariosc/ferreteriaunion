#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

# Trace from line 78 to see when main-card closes
stack = []
main_card_line = None

for i, line in enumerate(lines, 1):
    if i < 78 or i > 400:
        continue
    
    # Check for main-card open
    if 'class="main-card"' in line and '<div' in line:
        main_card_line = i
        print(f"Line {i}: MAIN-CARD OPENS")
    
    # Track opens
    for match in re.finditer(r'<div(\b[^>]*)>', line):
        stack.append(i)
    
    # Track closes
    closes = re.findall(r'</div>', line)
    for _ in closes:
        if stack:
            popped = stack.pop()
            if popped == 78:  # main-card closing
                print(f"Line {i}: MAIN-CARD CLOSES (was at line 78)")

print(f"\n\nMain-card opened at: {main_card_line}")
print(f"After line 400, stack is: {len(stack)} items")
print(f"Stack: {stack}")
