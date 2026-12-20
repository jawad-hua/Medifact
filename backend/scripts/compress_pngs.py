"""Shrink HCI screenshots for git: 256-colour palette PNG (visually identical for flat UI)."""
import sys
from pathlib import Path

from PIL import Image

total_before = total_after = 0
for root in sys.argv[1:]:
    for p in Path(root).rglob("*.png"):
        before = p.stat().st_size
        img = Image.open(p).convert("RGB")
        img.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(p, optimize=True)
        total_before += before
        total_after += p.stat().st_size
print(f"{total_before / 1e6:.1f} MB -> {total_after / 1e6:.1f} MB")
