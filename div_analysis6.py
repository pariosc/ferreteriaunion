#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

# Start from line 2 (inv-page)
stack = []
print("Starting from line 2 (inv-page):")
print("=" * 70)

# Just trace key sections
sections = [
    (2, 10, "start"),
    (75, 85, "main-card/tabs"),
    (130, 140, "end of toolbar"),
    (336, 342, "stock tab end"),
    (390, 395, "alertas end"),
    (528, 535, "movimientos table end"),
    (535, 542, "movimientos end")
]

for start, end, desc in sections:
    print(f"\n--- Section: {desc} (lines {start}-{end}) ---")
    for i in range(start, end + 1):
        line = lines[i-1]
        opens = len(re.findall(r'<div\b[^>]*>', line))
        closes = len(re.findall(r'</div>', line))
        
        for _ in range(opens):
            stack.append(i)
        for _ in range(closes):
            if stack:
                stack.pop()
            else:
                print(f"  ERROR at line {i}: trying to close empty stack")
    
    print(f"  Depth after line {end}: {len(stack)}")
    print(f"  Stack contents: {stack}")

print("\n" + "=" * 70)
print("FULL CHECK AT LINES 537-540:")
print("=" * 70)

# Now do full trace from line 2 to see exactly what's happening
stack = []
errors = []

for i, line in enumerate(lines, 1):
    if i > 540:
        break
    
    opens = len(re.findall(r'<div\b[^>]*>', line))
    closes = len(re.findall(r'</div>', line))
    
    for _ in range(opens):
        stack.append(i)
    for _ in range(closes):
        if stack:
            stack.pop()
        else:
            errors.append(i)

print(f"Errors at lines: {errors}")

# Let's look specifically at the last few lines to understand what's happening
print("\n" + "=" * 70)
print("LINES 530-540 in detail:")
print("=" * 70)

stack = []
for i in range(2, 541):
    line = lines[i-1]
    opens = len(re.findall(r'<div\b[^>]*>', line))
    closes = len(re.findall(r'</div>', line))
    
    if 530 <= i <= 540:
        print(f"Line {i}: +{opens} -{closes} = depth {len(stack)} | {line.strip()[:50]}")
    
    for _ in range(opens):
        stack.append(i)
    for _ in range(closes):
        if stack:
            stack.pop()

print(f"\nAfter line 540, remaining stack: {len(stack)}")
print("This SHOULD contain: inv-page (line 2) and main-card (line 78)")
