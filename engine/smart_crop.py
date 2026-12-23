"""Pure-Pillow visual saliency & subject-centered focal cropper (Ultimate v9.1).

Prevents blind center-cropping from slicing off people, rockets, or landmarks sitting
on the left or right third of a wide photo when converting to vertical 9:16 Shorts.
Uses edge-energy + local contrast saliency with a gentle upper-third bias (rule of thirds)
and zero extra pip dependencies beyond Pillow.
"""
from __future__ import annotations

from PIL import Image, ImageFilter


def compute_focal_centering(im: Image.Image) -> tuple[float, float]:
    """Returns normalized (cx, cy) centering coordinates in [0.18..0.82] x [0.22..0.62] for ImageOps.fit."""
    try:
        small = im.convert("L").resize((96, 96), Image.Resampling.BILINEAR)
        edges = small.filter(ImageFilter.FIND_EDGES)
        px = list(edges.getdata())
        w, h = edges.size

        # Ignore 4px border artifacts from FIND_EDGES
        total_w = 0.0
        sum_x = 0.0
        sum_y = 0.0
        for y in range(4, h - 4):
            # Mild upper-third priority (faces/heads/rockets usually sit in upper 60%)
            y_bias = 1.25 if y < int(h * 0.58) else 0.85
            row_off = y * w
            for x in range(4, w - 4):
                val = px[row_off + x]
                if val > 28:
                    wt = float(val * val) * y_bias
                    total_w += wt
                    sum_x += wt * (x / float(w - 1))
                    sum_y += wt * (y / float(h - 1))

        if total_w <= 1e-3:
            return (0.5, 0.42)

        cx = max(0.18, min(0.82, sum_x / total_w))
        cy = max(0.22, min(0.62, sum_y / total_w))
        return (round(cx, 3), round(cy, 3))
    except Exception:
        return (0.5, 0.42)
