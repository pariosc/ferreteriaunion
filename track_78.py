#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

stack = []

print("Lines 330-340 - when is main-card (78) being popped?")
print("=" * 70)

for i in range(330, 341):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    print(f"\nLine {i}: {line.strip()[:40]}")
    print(f"  Opens: {len(opens)}, Closes: {len(closes)}")
    
    old_stack = stack.copy()
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            popped = stack.pop()
            if popped == 78:
                print(f"  *** MAIN-CARD (78) IS BEING CLOSED HERE! ***")
            print(f"  Popped: line {popped}")
    
    if old_stack != stack:
        print(f"  Stack now: {stack}")
