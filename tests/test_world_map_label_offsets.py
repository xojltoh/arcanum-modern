#!/usr/bin/env python3
"""World map labels must stay next to their markers at any map zoom.

gamearea.mes gives some areas a label offset, e.g. Arbalah's House -140, 0 and
The Poachers Camp -120, -15. These are label pixels at the original 1:1 map:
the name goes left of the marker, sized for the English text. Modern multiplied
them by the map zoom while the text keeps its size, so zoomed in the names
drifted hundreds of pixels away from their markers.

This builds the label x/y placement from modern_panels.inc and checks that
left-offset labels end just left of their marker at every zoom, other labels
start just right of it, and y offsets do not grow with zoom.
"""
from pathlib import Path
import os, re, subprocess, tempfile

root = Path(__file__).resolve().parents[1]
panels = Path(os.environ.get('PANELS_INC', root / 'source/src/ui/modern_panels.inc')).read_text()

start = panels.index('static void draw_travel_labels(const ModernMap* map,SDL_FRect dest,float scale)\n{')
body = panels[start:panels.index('\n}\n', start)]
assert 'offset_x*scale' not in body and 'offset_y*scale' not in body, 'label offsets must not scale with the map'
# The placement lines, from the label x/y up to the right-edge fallback.
place = body[body.index('        float width='):body.index('        x=fmaxf(dest.x+4')]
place = re.sub(r'text_measure\(0,name\)', 'text_width', place)
define = re.search(r'#define MAP_LABEL_LEFT_OFFSET .*', panels)
assert define, 'missing MAP_LABEL_LEFT_OFFSET'

code = r'''
#include <math.h>
#include <stdio.h>
typedef struct { float x, y, w, h; } SDL_FRect;
typedef struct { int offset_x, offset_y; } ModernMapLabel;
DEFINE
static int check(int ox, int oy, float scale, float px, float py)
{
    SDL_FRect dest = { 0, 0, 4000, 3000 };
    ModernMapLabel l = { ox, oy }, *label = &l;
    float height = 20, text_width = 140;
    (void)scale;
PLACE
    if (ox <= MAP_LABEL_LEFT_OFFSET) {
        if (fabsf(x + width - (px - 14)) > 0.5f) { fprintf(stderr, "offset %d zoom %.1f: left label ends at %.1f, marker %.1f\n", ox, scale, x + width, px); return 1; }
    } else if (fabsf(x - (px + 14)) > 0.5f) { fprintf(stderr, "offset %d zoom %.1f: label starts at %.1f, marker %.1f\n", ox, scale, x, px); return 1; }
    if (fabsf(y - (py - height / 2 + oy)) > 0.5f) { fprintf(stderr, "y offset %d grew with zoom %.1f\n", oy, scale); return 1; }
    return 0;
}
int main(void)
{
    const int offsets[][2] = { { -140, 0 }, { -120, -15 }, { -80, 10 }, { -60, 10 }, { -40, -15 }, { -5, 15 }, { 0, 0 }, { 0, -15 } };
    for (unsigned i = 0; i < sizeof(offsets) / sizeof(offsets[0]); i++)
        for (float scale = 0.5f; scale <= 4.0f; scale += 0.5f)
            if (check(offsets[i][0], offsets[i][1], scale, 2000, 1500)) return 1;
    puts("PASS: world map labels stay next to their markers at every zoom");
    return 0;
}
'''.replace('DEFINE', define.group(0)).replace('PLACE', place)

with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / 'labels.c'
    exe = Path(tmp) / 'labels'
    src.write_text(code)
    cc = os.environ.get('CC', 'cc').split()
    subprocess.run(cc + ['-std=c11', '-Wall', '-Werror', '-Wno-unused-variable', '-g', '-fsanitize=address,undefined',
                         '-fno-sanitize-recover=all', str(src), '-o', str(exe), '-lm'], check=True)
    print(subprocess.run([str(exe)], check=True, stdout=subprocess.PIPE, text=True).stdout.strip())
