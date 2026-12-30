"""Check every illustration before assembling a year letter. No network calls."""
import base64
import re

try:
    from PIL import Image, ImageStat, ImageFilter
except ImportError:
    raise SystemExit("Illustration checks need Pillow. Install with python -m pip install 'Pillow>=10'.")


def slots(doc):
    yield 'cover', doc.get('cover')
    yield 'opening', doc['opening'].get('art')
    for index, row in enumerate(doc['stories'], 1):
        yield f'story-{index:02}', row.get('art')
    for name in ('summary', 'future', 'ending'):
        yield name, doc[name].get('art')


def inspect(path):
    if path.stat().st_size > 10*1024**2:
        raise ValueError('image exceeds 10 MiB')
    with Image.open(path, formats=('PNG', 'JPEG', 'WEBP')) as image:
        w, h = image.size
        if w < 720 or h < 1152 or not .48 <= w/h <= .75 or w*h > 24000000:
            raise ValueError('use a portrait at least 720 x 1152, ideally 9:16')
        if getattr(image, 'is_animated', False):
            raise ValueError('expected a single illustration')
        if image.getexif() or image.info.get('xmp'):
            raise ValueError('strip EXIF and XMP before export')
        image.load()
        if 'transparency' in image.info:
            raise ValueError('expected an opaque illustration')
        if 'A' in image.getbands() and image.getextrema()[-1][0] < 250:
            raise ValueError('expected a full-bleed opaque illustration')
        small = image.convert('RGB').resize((90, 160))
        mime = Image.MIME[image.format]
    # Reject gross palette and detail outliers. Narrative and likeness still need visual review.
    rgb = small.tobytes()
    pixels = list(zip(rgb[::3], rgb[1::3], rgb[2::3]))
    cool = sum(b > r+12 and b > g and r < 118 for r,g,b in pixels)
    warm = sum(r > b+30 and r > 155 and g > 65 for r,g,b in pixels)
    if cool < len(pixels)*.05 or warm < len(pixels)*.025:
        raise ValueError('missing deep blue shadows or warm light')
    grey = small.convert('L')
    edges = grey.filter(ImageFilter.FIND_EDGES).crop((2,2,88,158))
    if ImageStat.Stat(grey).stddev[0] < 22 or ImageStat.Stat(edges).mean[0] < 9:
        raise ValueError('too flat or too little detail')
    return mime, grey.resize((16,24)).tobytes()


def collect(doc, source, render=None):
    """An optional trusted host callback may render(slot, target, issue) locally.
    Without a callback the calling agent handles the reported slots using its image tool.
    No commands, providers or credentials are read from the manuscript.
    """
    root = source.parent / 'art'
    if root.is_symlink():
        raise ValueError('Unsafe art directory')
    if render:
        root.mkdir(exist_ok=True)
    pictures, seen, errors, assigned = {}, {}, [], set()
    total = 0
    for slot, filename in slots(doc):
        if not isinstance(filename, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}\.(png|webp|jpe?g)', filename, re.I):
            errors.append(slot + ': supply a local illustration filename')
            continue
        if filename.lower() in assigned:
            errors.append(f'{slot}: reused filename {filename}, assign a unique file')
            continue
        assigned.add(filename.lower())
        path = root / filename
        if path.is_symlink() or path.resolve().parent != root.resolve():
            raise ValueError('Unsafe art path for ' + slot)
        reason = 'missing file'
        for attempt in range(4 if render else 1):
            try:
                if attempt:
                    if path.is_symlink():
                        raise ValueError('unsafe file')
                    render(slot, path, reason)
                if path.is_symlink() or not path.is_file():
                    raise ValueError('missing or unsafe file')
                mime, preview = inspect(path)
                for other, prev in seen.items():
                    if sum(abs(a-b) for a,b in zip(preview,prev)) < len(prev)*3:
                        raise ValueError('same illustration as ' + other)
                raw = path.read_bytes()
                total += len(raw)
                seen[slot] = preview
                pictures[slot] = 'data:'+mime+';base64,'+base64.b64encode(raw).decode('ascii')
                break
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
                reason = str(exc)
        else:
            errors.append(f'{slot} ({filename}): {reason}')
    if errors:
        raise ValueError('RETRY_ART — redraw only these slots with the approved style reference:\n'+'\n'.join(errors))
    if total > 48*1024**2:
        raise ValueError('Compress illustrations to less than 48 MiB total')
    return pictures


def proof(pictures):
    return ('<!doctype html><meta charset=utf-8><title>插画校样</title>'
            '<style>body{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;background:#11182b;color:#ffe7a6}'
            'figure{margin:0}img{width:100%;height:auto;display:block}figcaption{padding:5px}</style>'
            + ''.join(f'<figure><img src="{image}"><figcaption>{slot}</figcaption></figure>'
                      for slot, image in pictures.items()))
