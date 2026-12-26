#!/usr/bin/env python3
"""The world map must draw every tile its view touches.

wmap_world_refresh_rect counted columns as width / tile_width + 1 from the
first visible tile. When the view starts partway into a tile, one more column
is visible, and it stayed black at the right edge. Modern draws the world map
through this function at large sizes, so a black band appeared and disappeared
while the map scrolled during travel.

This builds wmap_visible_tile_end from wmap_ui.c and compares it with a
brute-force tile intersection for many offsets, sizes and tile sizes, then
checks that wmap_world_refresh_rect uses it for both axes.
"""
from pathlib import Path
import os, subprocess, tempfile

root = Path(__file__).resolve().parents[1]
wmap = Path(os.environ.get('WMAP_UI_C', root / 'source/src/ui/wmap_ui.c')).read_text()


def fn(signature):
    marker = '\n' + signature + '\n{'
    assert marker in wmap, 'missing ' + signature
    start = wmap.index(marker) + 1
    return wmap[start:wmap.index('\n}\n', start) + 2] + '\n'


refresh = fn('void wmap_world_refresh_rect(TigRect* rect)')
assert 'max_x = wmap_visible_tile_end(offset_x, tmp_rect.width, v2->rect.width, wmap_info->num_hor_tiles);' in refresh, \
    'columns must come from the visible span'
assert 'max_y = wmap_visible_tile_end(offset_y, tmp_rect.height, v2->rect.height, wmap_info->num_vert_tiles);' in refresh, \
    'rows must come from the visible span'

code = r'''
#include <stdio.h>
HELPER
static int brute(int offset, int size, int tile, int count)
{
    int end = 0;
    for (int i = 0; i < count; i++) {
        int a = i * tile, b = a + tile;
        if (a < offset + size && b > offset) end = i + 1;
    }
    return end;
}
int main(void)
{
    long cases = 0;
    for (int tile = 1; tile <= 64; tile += 7)
        for (int count = 1; count <= 12; count++)
            for (int offset = -3 * tile; offset <= count * tile; offset++)
                for (int size = 1; size <= count * tile + tile; size += 3) {
                    /* A view past the last tile draws nothing: the caller's first
                     * tile, offset / tile, is already past the end. */
                    if (offset >= count * tile) continue;
                    int got = wmap_visible_tile_end(offset, size, tile, count);
                    int want = brute(offset, size, tile, count);
                    if (got != want) {
                        fprintf(stderr, "offset %d size %d tile %d count %d: %d tiles, expected %d\n",
                            offset, size, tile, count, got, want);
                        return 1;
                    }
                    cases++;
                }
    printf("PASS: world map draws every tile its view touches (%ld spans)\n", cases);
    return 0;
}
'''.replace('HELPER', 'static ' + fn('static int wmap_visible_tile_end(int offset, int size, int tile_size, int count)').replace('static static', 'static'))

with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / 'tiles.c'
    exe = Path(tmp) / 'tiles'
    src.write_text(code.replace('static static', 'static'))
    cc = os.environ.get('CC', 'cc').split()
    subprocess.run(cc + ['-std=c11', '-Wall', '-Werror', '-g', '-fsanitize=address,undefined',
                         '-fno-sanitize-recover=all', str(src), '-o', str(exe)], check=True)
    print(subprocess.run([str(exe)], check=True, stdout=subprocess.PIPE, text=True).stdout.strip())
