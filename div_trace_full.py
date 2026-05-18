#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

stack = []

# Trace full from line 2
for i, line in enumerate(lines, 1):
    if i > 400:
        break
    
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    # Add opens
    for o in opens:
        # Get the div class/attributes for debugging
        name = "div"
        if 'class=' in o:
            m = re.search(r'class="([^"]*)"', o)
            if m:
                name = m.group(1)[:20]
        stack.append((i, name))
    
    # Process closes
    for c in closes:
        if stack:
            popped = stack.pop()
    
    # Print interesting points
    if i == 338:  # stock tab end
        print(f"After line 338 (stock tab closes): depth={len(stack)}")
        print(f"  Stack: {stack}")
    if i == 393:  # alertas tab end
        print(f"After line 393 (alertas tab closes): depth={len(stack)}")
        print(f"  Stack: {stack}")
    if i == 395:  # before movimientos
        print(f"After line 395 (before movimientos): depth={len(stack)}")
        print(f"  Stack: {stack}")

print("\n" + "=" * 60)
print("The problem: at line 393 depth should be 1 (inv-page), not 0")
print("Because main-card (line 78) should still be open!")
print("=" * 60)
