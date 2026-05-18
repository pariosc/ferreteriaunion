#!/usr/bin/env python3
import re
import sys

HTML_FILE = "/home/oscar/Escritorio/saavedracolors/frontend_pos/src/app/pages/inventario/inventario.component.html"

def analyze_html():
    with open(HTML_FILE, 'r') as f:
        lines = f.readlines()
    
    total_opens = 0
    total_closes = 0
    opens = []
    closes = []
    
    # Regex patterns
    # Match opening div tags (including self-closing ones and ones with attributes)
    open_pattern = re.compile(r'<div\b[^>]*>')
    # Match closing div tags
    close_pattern = re.compile(r'</div>')
    # Match *ngIf and *ngFor as they're structural directives
    structural_pattern = re.compile(r'<\*?ng(?:If|For)')
    
    print("=" * 70)
    print("COMPREHENSIVE DIV TAG ANALYSIS")
    print("=" * 70)
    
    for i, line in enumerate(lines, 1):
        # Count opening divs
        opens_in_line = len(open_pattern.findall(line))
        if opens_in_line > 0:
            total_opens += opens_in_line
            opens.append((i, line.strip()))
        
        # Count closing divs
        closes_in_line = len(close_pattern.findall(line))
        if closes_in_line > 0:
            total_closes += closes_in_line
            closes.append((i, line.strip()))
    
    print(f"\nTOTALS:")
    print(f"  Opening <div> tags: {total_opens}")
    print(f"  Closing </div> tags: {total_closes}")
    print(f"  Difference: {total_opens - total_closes}")
    
    print(f"\n\nLINE NUMBERS OF OPENING <div> TAGS ({len(opens)} total):")
    for line_num, content in opens:
        print(f"  Line {line_num}: {content[:80]}...")
    
    print(f"\n\nLINE NUMBERS OF CLOSING </div> TAGS ({len(closes)} total):")
    for line_num, content in closes:
        print(f"  Line {line_num}: {content[:80]}...")

    # Detailed nesting analysis for lines 395-540 (movimientos section)
    print("\n" + "=" * 70)
    print("NESTING ANALYSIS FOR LINES 395-540 (MOVIMIENTOS TAB)")
    print("=" * 70)
    
    stack = []  # Stack of (line, tag)
    
    for i, line in enumerate(lines, 1):
        if i < 395 or i > 540:
            continue
            
        # Find all div tags in this line
        # Use more precise regex that handles attributes
        line_content = line
        
        # Find opening div tags
        for match in re.finditer(r'<div(\b[^>]*)>', line_content):
            attrs = match.group(1) if match.group(1) else ""
            # Check for structural directives that create implicit open/close
            if '*ngIf' in attrs or '*ngFor' in attrs:
                stack.append((i, f"<div {attrs[:30]}...> (*ngIf/For)"))
            else:
                stack.append((i, f"<div{attrs}>"))
        
        # Find closing div tags
        for match in re.finditer(r'</div>', line_content):
            if stack:
                opened = stack.pop()
                print(f"  Line {i}: CLOSES - started at line {opened[0]}: {opened[1][:50]}")
            else:
                print(f"  Line {i}: ERROR - extra closing div (stack empty)!")
    
    if stack:
        print(f"\n  UNCLOSED DIVS at end of section: {len(stack)}")
        for s in stack:
            print(f"    Line {s[0]}: {s[1]}")
    
    print("\n" + "=" * 70)
    print("DETAILED LINE-BY-LINE FOR 395-540")
    print("=" * 70)
    
    depth = 0
    for i, line in enumerate(lines, 1):
        if i < 395 or i > 540:
            continue
        
        opens_in_line = len(re.findall(r'<div\b[^>]*>', line))
        closes_in_line = len(re.findall(r'</div>', line))
        
        if opens_in_line > 0 or closes_in_line > 0:
            depth += opens_in_line - closes_in_line
            marker = "  " * depth
            print(f"{marker}Line {i}: +{opens_in_line} -{closes_in_line} = depth {depth}")
            print(f"{marker}  {line.strip()[:70]}")
            
            if depth < 0:
                print("*** ERROR: NEGATIVE DEPTH ***")

    print("\n" + "=" * 70)
    print("CHECKING FOR SPECIFIC ISSUES")
    print("=" * 70)
    
    # Check for malformed tags (unclosed < without >)
    print("\n1. Checking for unclosed angle brackets in text:")
    for i, line in enumerate(lines, 1):
        if '<' in line and '>' not in line and not line.strip().startswith('<'):
            print(f"   Line {i}: {line.strip()}")
    
    # Check for div inside td or th (can cause issues)
    print("\n2. Checking for <div> inside <td>/<th>:")
    in_table = False
    in_td = False
    for i, line in enumerate(lines, 1):
        if '<table' in line:
            in_table = True
        if '</table>' in line:
            in_table = False
            in_td = False
        if in_table:
            if '<td' in line or '<th' in line:
                in_td = True
            if '</td>' in line or '</th>' in line:
                in_td = False
            if in_td and '<div' in line:
                print(f"   Line {i}: {line.strip()[:80]}")
    
    # Check for self-closing divs
    print("\n3. Checking for self-closing divs (/>):")
    for i, line in enumerate(lines, 1):
        if re.search(r'<div[^>]*\/>', line):
            print(f"   Line {i}: {line.strip()}")
    
    # Check for missing closing for specific opens
    print("\n4. Checking if main-card div is properly closed:")
    main_card_open = None
    main_card_close = None
    for i, line in enumerate(lines, 1):
        if '<div class="main-card"' in line and main_card_open is None:
            main_card_open = i
        if '</div>' in line and main_card_open and main_card_close is None:
            # Check if this is the main-card close
            if i - main_card_open > 50:  # Far apart
                print(f"   Potential close at line {i}, distance: {i - main_card_open}")
                main_card_close = i
    
    print(f"\n   main-card open: {main_card_open}, close: {main_card_close}")
    
    print("\n" + "=" * 70)
    print("FULL NESTING TRACE (WHOLE FILE)")
    print("=" * 70)
    
    depth = 0
    max_depth = 0
    max_depth_line = 0
    issues = []
    
    for i, line in enumerate(lines, 1):
        opens_in_line = len(re.findall(r'<div\b[^>]*>', line))
        closes_in_line = len(re.findall(r'</div>', line))
        
        depth += opens_in_line - closes_in_line
        
        if depth > max_depth:
            max_depth = depth
            max_depth_line = i
            
        if depth < 0:
            issues.append((i, f"NEGATIVE DEPTH at line {i}: {line.strip()[:50]}"))
            depth = 0  # Reset to avoid cascading issues
    
    print(f"Max nesting depth: {max_depth} at line {max_depth_line}")
    
    if issues:
        print(f"\nISSUES FOUND: {len(issues)}")
        for issue in issues:
            print(f"  {issue[0]}: {issue[1]}")

if __name__ == '__main__':
    analyze_html()
