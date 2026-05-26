"""
Visual Engine -- Native SVG Guitar Fretboard Generator.

Generates a beautiful SVG representation of a guitar neck with 
highlighted scale notes based on the root and scale type.
No external libraries required.
"""

def generate_scale_svg(scale_name, root_note):
    """
    Generate an SVG string for a guitar fretboard highlighting the given scale.
    
    Args:
        scale_name (str): The name of the scale (e.g., "Major Pentatonic", "Minor", "Blues")
        root_note (str): The root note (e.g., "G", "A#")
        
    Returns:
        str: An SVG string
    """
    scale_name = scale_name.lower()
    
    # Standard tuning (E A D G B E), highest string first
    strings = ['E', 'B', 'G', 'D', 'A', 'E']
    
    # 12 chromatic notes
    chromatic = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
    
    # Scale intervals (semitones from root)
    intervals = {
        'major': [0, 2, 4, 5, 7, 9, 11],
        'minor': [0, 2, 3, 5, 7, 8, 10],
        'major pentatonic': [0, 2, 4, 7, 9],
        'minor pentatonic': [0, 3, 5, 7, 10],
        'blues': [0, 3, 5, 6, 7, 10],
        'dorian': [0, 2, 3, 5, 7, 9, 10],
        'mixolydian': [0, 2, 4, 5, 7, 9, 10],
    }
    
    # Find closest match if exact name not found
    matched_scale = 'major'
    for k in intervals.keys():
        if k in scale_name:
            matched_scale = k
            break
            
    scale_intervals = intervals.get(matched_scale, intervals['major'])
    
    # Resolve root index
    root_idx = 0
    for i, note in enumerate(chromatic):
        if note == root_note or (len(root_note)>1 and root_note[0] == note[0] and root_note[1]=='b' and chromatic[(i+1)%12]==note[0]): # rudimentary flat handling
             if root_note == note:
                 root_idx = i
                 break
             
    # Calculate all notes in the scale
    scale_notes_indices = [(root_idx + interval) % 12 for interval in scale_intervals]
    scale_notes = [chromatic[idx] for idx in scale_notes_indices]
    
    # SVG Dimensions
    num_frets = 15 # Render 15 frets
    fret_width = 50
    string_spacing = 30
    padding_x = 40
    padding_y = 30
    
    width = (num_frets * fret_width) + (padding_x * 2)
    height = (5 * string_spacing) + (padding_y * 2)
    
    # Colors matching the design system
    bg_color = "transparent"
    fretboard_color = "rgba(255,255,255,0.02)"
    string_color = "rgba(255,255,255,0.4)"
    fret_color = "rgba(255,255,255,0.15)"
    nut_color = "rgba(255,255,255,0.6)"
    
    root_dot_color = "#a78bfa" # Accent primary
    scale_dot_color = "#60a5fa" # Accent secondary
    text_color = "#ffffff"
    
    svg = [
        f'<svg width="100%" height="100%" viewBox="0 0 {width} {height}" xmlns="http://www.w3.org/2000/svg">',
        f'<rect width="{width}" height="{height}" fill="{bg_color}" rx="8"/>',
        f'<rect x="{padding_x}" y="{padding_y}" width="{num_frets*fret_width}" height="{5*string_spacing}" fill="{fretboard_color}" rx="4"/>'
    ]
    
    # Fret markers (dots)
    marker_frets = [3, 5, 7, 9, 15]
    double_marker_frets = [12]
    
    for fret in marker_frets:
        if fret <= num_frets:
            cx = padding_x + (fret - 0.5) * fret_width
            cy = padding_y + (2.5 * string_spacing)
            svg.append(f'<circle cx="{cx}" cy="{cy}" r="6" fill="rgba(255,255,255,0.08)"/>')
            
    for fret in double_marker_frets:
        if fret <= num_frets:
            cx = padding_x + (fret - 0.5) * fret_width
            cy1 = padding_y + (1.5 * string_spacing)
            cy2 = padding_y + (3.5 * string_spacing)
            svg.append(f'<circle cx="{cx}" cy="{cy1}" r="6" fill="rgba(255,255,255,0.08)"/>')
            svg.append(f'<circle cx="{cx}" cy="{cy2}" r="6" fill="rgba(255,255,255,0.08)"/>')
            
    # Draw Frets (vertical lines)
    for i in range(num_frets + 1):
        x = padding_x + i * fret_width
        stroke = nut_color if i == 0 else fret_color
        stroke_width = 4 if i == 0 else 2
        svg.append(f'<line x1="{x}" y1="{padding_y}" x2="{x}" y2="{height-padding_y}" stroke="{stroke}" stroke-width="{stroke_width}"/>')
        # Fret numbers
        if i > 0 and i % 2 != 0:
             svg.append(f'<text x="{x - fret_width/2}" y="{height - 5}" font-family="monospace" font-size="10" fill="rgba(255,255,255,0.3)" text-anchor="middle">{i}</text>')

    # Draw Strings (horizontal lines)
    for i in range(6):
        y = padding_y + i * string_spacing
        stroke_width = 1 + (i * 0.4) # Thicker strings at the bottom
        svg.append(f'<line x1="{padding_x}" y1="{y}" x2="{width-padding_x}" y2="{y}" stroke="{string_color}" stroke-width="{stroke_width}"/>')
        # Open string names
        svg.append(f'<text x="{padding_x - 15}" y="{y + 4}" font-family="monospace" font-size="12" font-weight="bold" fill="rgba(255,255,255,0.5)">{strings[i]}</text>')
        
    # Plot Notes
    for string_idx, open_note in enumerate(strings):
        open_note_idx = chromatic.index(open_note)
        
        for fret in range(num_frets + 1):
            current_note_idx = (open_note_idx + fret) % 12
            current_note = chromatic[current_note_idx]
            
            if current_note in scale_notes:
                is_root = (current_note == chromatic[root_idx])
                fill_color = root_dot_color if is_root else scale_dot_color
                r = 10 if is_root else 8
                
                # X coordinate: 0 is open string, placed slightly behind the nut
                if fret == 0:
                    cx = padding_x - 15
                    # Don't draw over the string name, just skip visual open note circle for cleaner look,
                    # or draw small circle. Let's draw a small circle next to the letter.
                    cx = padding_x - 30
                else:
                    cx = padding_x + (fret - 0.5) * fret_width
                    
                cy = padding_y + string_idx * string_spacing
                
                if fret > 0:
                     svg.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{fill_color}"/>')
                     svg.append(f'<text x="{cx}" y="{cy+4}" font-family="monospace" font-size="10" font-weight="bold" fill="{text_color}" text-anchor="middle">{current_note}</text>')

    svg.append('</svg>')
    return '\n'.join(svg)
