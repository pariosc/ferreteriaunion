#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

# The correct structure should be:
# Line 2: opens inv-page
# Line 78: opens main-card
# ... tabs and content ...
# Line 539: closes main-card  
# Line 540: closes inv-page

# Let's verify this by starting from line 2
stack = []

for i, line in enumerate(lines, 1):
    if i > 540:
        break
    
    # Track opens
    opens = len(re.findall(r'<div\b[^>]*>', line))
    for _ in range(opens):
        stack.append(i)
    
    # Track closes
    closes = re.findall(r'</div>', line)
    for _ in closes:
        if stack:
            popped = stack.pop()
            if popped == 78 and i == 539:
                print(f"Line {i}: main-card (opened at 78) closes correctly")
            elif popped == 2 and i == 540:
                print(f"Line {i}: inv-page (opened at 2) closes correctly")

print(f"\nAfter line 540, remaining stack: {len(stack)}")
print(f"Stack: {stack}")
