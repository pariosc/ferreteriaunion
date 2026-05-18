#!/usr/bin/env python3
import re

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

with open(HTML_FILE, 'r') as f:
    lines = f.readlines()

stack = []
errors = []

print("=" * 70)
print("FINAL ANALYSIS: Tracing full file")
print("=" * 70)

for i, line in enumerate(lines, 1):
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            stack.pop()
        else:
            errors.append(i)

print(f"\nTotal errors (extra closing divs): {len(errors)}")
print(f"Error at lines: {errors}")

print("\n" + "=" * 70)
print("WHAT SHOULD HAVE BEEN OPEN AT LINES 537-540:")
print("=" * 70)

# Reset and trace to line 536
stack = []
for i in range(1, 537):
    line = lines[i-1]
    opens = re.findall(r'<div\b[^>]*>', line)
    closes = re.findall(r'</div>', line)
    
    for _ in opens:
        stack.append(i)
    for _ in closes:
        if stack:
            stack.pop()

print(f"At line 536 (after stock is done), stack has {len(stack)} items:")
print(f"  {stack}")

print("\nLooking at lines 537-540:")
for i in range(537, 541):
    print(f"  Line {i}: {lines[i-1].strip()}")

print("\n" + "=" * 70)
print("THE PROBLEM:")
print("=" * 70)
print("""
Lines 537, 539, 540 are THREE extra closing </div> tags that have 
no matching opening <div> tags.

Looking at the structure:
- Line 78 opens main-card
- Line 540 closes inv-page (line 2)
- Line 539 should close main-card (line 78)  

BUT: Line 537 is COMPLETELY EXTRA - it tries to close something 
that was already properly closed at line 528!

The stack is empty at line 537 because:
- The movimientos tab div (396) was closed at line 453
- The table-wrap (454) was closed at line 528  
- The paginator (529) was closed at line 536

So there is NOTHING left to close at line 537!

Line 539 and 540 are also problematic because there's nothing 
on the stack at that point either.
""")

print("=" * 70)
print("SOLUTION:")
print("=" * 70)
print("""
To fix the error "Unexpected closing tag 'div'" at line 540:

Option 1 - If the intent is to close main-card and inv-page:
  - Line 537: DELETE this line (it's an extra close)
  - Line 539: This should close main-card (line 78) - KEEP
  - Line 540: This should close inv-page (line 2) - KEEP

Option 2 - If the intent is different, need to verify which 
           divs should actually be open at this point.

The simplest fix is to DELETE line 537 entirely.
""")
