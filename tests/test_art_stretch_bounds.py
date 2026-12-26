#!/usr/bin/env python3
"""Stretched art blits must read only pixels inside the frame.

World zoom draws objects through the stretched path of art_blit. When such a
blit was clipped by the screen, art_blit converted the clipped destination
pixels to source pixels by dividing by the src/dst ratio instead of multiplying.
Enlarged art then started too far into the frame and the stretched loops read
past its pixels (ASan: heap-buffer-overflow in art_blit from object_draw).
Rounding could also step one source pixel past the clipped frame at the last
column or row; art_stretch_span trims those destination pixels.

This builds art_blit's own clipping code and art_stretch_span from art.c under
ASan/UBSan, then samples the frame exactly as the stretched loops do, plain and
mirrored, for many sizes, scales and clip positions.
"""
from pathlib import Path
import os, subprocess, tempfile

root = Path(__file__).resolve().parents[1]
art = Path(os.environ.get('ART_C', root / 'source/first_party/tig/src/art.c')).read_text()

start = art.index('    if (tig_rect_intersection(blit_info->src_rect, &bounds, &src_rect) != TIG_OK) {')
end = art.index('    if ((blit_info->flags & TIG_ART_BLT_PALETTE_OVERRIDE) != 0) {', start)
clip = art[start:end]
span = ''
if 'static int art_stretch_span(int count, float ratio, int available)\n{' in art:
    s = art.index('static int art_stretch_span(int count, float ratio, int available)\n{')
    span = art[s:art.index('\n}\n', s) + 3]

code = r'''
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#define TIG_OK 0
#define TIG_ERR_GENERIC 1
typedef struct { int x, y, width, height; } TigRect;
typedef struct { TigRect* src_rect; TigRect* dst_rect; int dst_video_buffer; } TigArtBlitInfo;
typedef struct { int width, height; } VideoBufferData;
static void tig_video_buffer_unlock(int buffer) { (void)buffer; }
static int tig_rect_intersection(const TigRect* a, const TigRect* b, TigRect* r)
{
    int x0 = a->x > b->x ? a->x : b->x, y0 = a->y > b->y ? a->y : b->y;
    int x1 = a->x + a->width < b->x + b->width ? a->x + a->width : b->x + b->width;
    int y1 = a->y + a->height < b->y + b->height ? a->y + a->height : b->y + b->height;
    if (x0 >= x1 || y0 >= y1) return TIG_ERR_GENERIC;
    *r = (TigRect){ x0, y0, x1 - x0, y1 - y0 };
    return TIG_OK;
}
SPAN
/* art_blit's clipping, verbatim. */
static int clip_blit(TigArtBlitInfo* blit_info, int width, int height, VideoBufferData video_buffer_data,
    float width_ratio, float height_ratio, TigRect* out_src, TigRect* out_dst)
{
    bool stretched = true;
    TigRect bounds, src_rect, tmp_rect, dst_rect;
    bounds.x = 0;
    bounds.y = 0;
    bounds.width = width;
    bounds.height = height;
CLIP
    *out_src = src_rect;
    *out_dst = dst_rect;
    return 1;
}

static unsigned long seed = 12345;
static int rnd(int lo, int hi) { seed = seed * 6364136223846793005ul + 1442695040888963407ul; return lo + (int)((seed >> 33) % (unsigned long)(hi - lo + 1)); }

int main(void)
{
    long blits = 0;
    for (int iter = 0; iter < 60000; iter++) {
        int width = rnd(1, 90), height = rnd(1, 90);
        TigRect src = { 0, 0, width, height };
        if (rnd(0, 3) == 0) {
            src.x = rnd(0, width - 1); src.y = rnd(0, height - 1);
            src.width = rnd(1, width - src.x); src.height = rnd(1, height - src.y);
        }
        float scale = rnd(25, 400) / 100.0f;
        TigRect dst = { rnd(-120, 200), rnd(-120, 150), (int)(src.width * scale), (int)(src.height * scale) };
        if (dst.width < 1 || dst.height < 1 || (dst.width == src.width && dst.height == src.height)) continue;
        TigArtBlitInfo info = { &src, &dst, 0 };
        float width_ratio = (float)src.width / (float)dst.width;
        float height_ratio = (float)src.height / (float)dst.height;
        TigRect s, d;
        if (!clip_blit(&info, width, height, (VideoBufferData){ 200, 150 }, width_ratio, height_ratio, &s, &d)) continue;
        for (int mirrored = 0; mirrored < 2; mirrored++) {
            /* Exact-size buffer: ASan flags any read outside the frame. */
            uint8_t* frame = malloc((size_t)width * height);
            for (int i = 0; i < width * height; i++) frame[i] = (uint8_t)i;
            /* Plain and FLIP_X starts and steps, as art_blit sets them. */
            uint8_t* src_pixels = frame + width * s.y + (mirrored ? width - s.x - 1 : s.x);
            int src_step = mirrored ? -1 : 1, src_pitch = width;
            uint8_t* prev_src_pixels = src_pixels;
            volatile unsigned sum = 0;
            float height_error = 0.5f;
            for (int y = 0; y < d.height; y++) {
                float width_error = 0.5f;
                for (int x = 0; x < d.width; x++) {
                    sum += *src_pixels;
                    width_error += width_ratio;
                    while (width_error > 1.0f) { src_pixels += src_step; width_error -= 1.0f; }
                }
                src_pixels = prev_src_pixels;
                height_error += height_ratio;
                while (height_error > 1.0f) { src_pixels += src_pitch; height_error -= 1.0f; }
                prev_src_pixels = src_pixels;
            }
            free(frame);
            blits++;
        }
    }
    printf("PASS: %ld stretched, clipped blits stay inside their frames\n", blits);
    return 0;
}
'''.replace('SPAN', span).replace('CLIP', clip)

# The fix keeps both parts: multiplying the clipped destination by the ratio,
# and trimming the span. Check the source too, so a partial revert is caught.
assert '(float)(dst_rect.x - tmp_rect.x) * width_ratio' in art, 'clipped destination must be scaled by the ratio'
assert 'art_stretch_span(dst_rect.width, width_ratio, src_rect.width)' in art, 'stretched width must be trimmed'
assert 'art_stretch_span(dst_rect.height, height_ratio, src_rect.height)' in art, 'stretched height must be trimmed'

with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp) / 'stretch.c'
    exe = Path(tmp) / 'stretch'
    src.write_text(code)
    cc = os.environ.get('CC', 'cc').split()
    subprocess.run(cc + ['-std=c11', '-Wall', '-Werror', '-Wno-unused-function', '-g', '-O1',
                         '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                         str(src), '-o', str(exe)], check=True)
    print(subprocess.run([str(exe)], check=True, stdout=subprocess.PIPE, text=True).stdout.strip())
