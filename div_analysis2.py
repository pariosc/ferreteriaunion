#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

print("=" * 70)
print("DETAILED OPEN/CLOSE MAPPING FOR MOVIMIENTOS SECTION (396-540)")
print("=" * 70)

# Track what should be open at any point
open_stack = []

for i, line in enumerate(lines, 1):
    if i < 396 or i > 540:
        continue
    
    # Find all div openings in this line
    for match in re.finditer(r'<div(\b[^>]*)>', line):
        attrs = match.group(1)
        name = attrs[:40] if attrs else "unnamed"
        open_stack.append((i, name))
        print(f"Line {i:3d} OPEN:  <div{name}...>  (stack depth: {len(open_stack)})")
    
    # Find all div closings in this line
    closes = re.findall(r'</div>', line)
    for _ in closes:
        if open_stack:
            opened = open_stack.pop()
            print(f"Line {i:3d} CLOSE: </div>  (was opened at line {opened[0]}: {opened[1][:30]}...)  (stack depth: {len(open_stack)})")
        else:
            print(f"Line {i:3d} CLOSE: </div>  *** ERROR: NO MATCHING OPEN ***")

print("\n" + "=" * 70)
print("REMAINING OPEN TAGS AT END OF MOVIMIENTOS SECTION")
print("=" * 70)
for item in open_stack:
    print(f"  Line {item[0]}: {item[1]}")

print("\n" + "=" * 70)
print("LOOKING AT LINES 78-540 TO FIND PROPER CLOSING")
print("=" * 70)

# Check if main-card and inv-page are properly closed
inv_page_open = None
main_card_open = None

for i, line in enumerate(lines, 1):
    if '<div class="inv-page"' in line:
        inv_page_open = i
    if '<div class="main-card"' in line:
        main_card_open = i
        
print(f"inv-page opens at: {inv_page_open}")
print(f"main-card opens at: {main_card_open}")

# Find where they close
for i, line in enumerate(lines, 1):
    if i < 78:
        continue
    if '</div>' in line:
        # Check if this could be main-card or inv-page close
        # Based on nesting, at the end of movimientos section:
        # Line 537: closes table-wrap
        # Line 539: closes main-card  
        # Line 540: closes inv-page
        print(f"Line {i}: {line.strip()}")
