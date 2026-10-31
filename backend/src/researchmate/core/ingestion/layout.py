"""Reading-order heuristics for single- and two-column pages."""

from __future__ import annotations

# a block counts as "full width" when it spans most of the page or crosses the centre gutter
FULL_WIDTH_RATIO = 0.6
GUTTER_TOLERANCE = 12.0


def order_blocks[T](blocks: list[tuple[list[float], T]], page_width: float) -> list[T]:
    """Order (bbox, item) pairs: full-width blocks split the page into bands; inside a band the left column
    is read top-to-bottom before the right column. Single-column pages reduce to top-to-bottom order."""
    mid = page_width / 2
    tagged = []
    for bbox, item in blocks:
        x0, y0, x1, _ = bbox
        if x1 <= mid + GUTTER_TOLERANCE:
            col = 0
        elif x0 >= mid - GUTTER_TOLERANCE:
            col = 1
        elif (x1 - x0) >= FULL_WIDTH_RATIO * page_width or (x0 < mid < x1):
            col = -1
        else:
            col = 0
        tagged.append((y0, x0, col, item))

    two_column = {c for _, _, c, _ in tagged if c >= 0} == {0, 1}
    if not two_column:
        return [item for _, _, _, item in sorted(tagged, key=lambda t: (t[0], t[1]))]

    full = sorted((t for t in tagged if t[2] == -1), key=lambda t: t[0])
    cols = sorted((t for t in tagged if t[2] >= 0), key=lambda t: t[0])
    out: list[T] = []
    band_start = float("-inf")
    for f in [*full, None]:
        band_end = f[0] if f is not None else float("inf")
        band = [t for t in cols if band_start <= t[0] < band_end]
        out.extend(t[3] for t in sorted(band, key=lambda t: (t[2], t[0], t[1])))
        if f is not None:
            out.append(f[3])
            band_start = f[0]
    return out
