"""Optional offline helper. Pillow is needed only for slicing."""
import sys
from pathlib import Path

if len(sys.argv) != 3:
    raise SystemExit("Usage: split.py screenshot new-directory")
try:
    from PIL import Image, ImageOps
except ImportError:
    raise SystemExit("Optional component unavailable: Pillow. Read the image directly or use extracted text.")

folder = Path(sys.argv[2])
with Image.open(sys.argv[1]) as src:
    if src.width * src.height > 64000000:
        raise SystemExit("Image too large. Use shorter screenshots.")
    im = ImageOps.exif_transpose(src)
    folder.mkdir(parents=True, exist_ok=False)
    h = min(2200, max(1000, round(im.width * 1.8)))
    for i, top in enumerate(range(0, im.height, h * 4 // 5)):
        bottom = min(top + h, im.height)
        strip = im.crop((0, top, im.width, bottom)).convert('RGB')
        strip.info.clear()
        strip.save(folder / f'{i+1:03d}-{top}-{bottom}.png')
        if bottom == im.height:
            break
    print(i+1, 'overlapping crops. Review in filename order.')
