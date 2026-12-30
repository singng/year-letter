"""Compile a curated memory draft into a self-contained reader. Python 3.9+."""
import argparse
import base64
import html
import json
import re
import secrets
import subprocess
import sys
from pathlib import Path

SCENES = {'city', 'night', 'forest', 'sea', 'dawn', 'snow'}
BASE = Path(__file__).resolve().parents[1]


def value(obj, key, size, required=False):
    t = obj.get(key, '')
    if not isinstance(t, str) or (required and not t.strip()) or len(t.strip()) > size:
        raise ValueError(f'{key} must be text of {1 if required else 0}–{size} characters')
    return t.strip()


def compile_book(source):
    if source.stat().st_size > 1024 * 1024:
        raise ValueError('Use a text draft. Keep illustrations in art/ beside it.')
    doc = json.loads(source.read_text(encoding='utf-8-sig'))
    if not isinstance(doc, dict):
        raise ValueError('Expected a JSON object')
    year = doc.get('year')
    if type(year) is not int or not 1900 <= year <= 2099:
        raise ValueError('year must be an integer from 1900 to 2099')
    pages = doc.get('stories')
    if not isinstance(pages, list) or not 1 <= len(pages) <= 24:
        raise ValueError('Include 1–24 stories.')
    result = dict(year=year, name=value(doc, 'name', 12, True),
                  subject=value(doc, 'subject', 16, True), id=secrets.token_hex(15))
    ticket = doc.get('ticket', {})
    if not isinstance(ticket, dict):
        raise ValueError('ticket must be an object')
    moment = ticket.get('story', 1)
    if type(moment) is not int or not 1 <= moment <= len(pages):
        raise ValueError('ticket.story must point to a story, counting from 1')
    result['ticket'] = {'line': ' '.join(value(ticket, 'line', 28).split()), 'story': moment}
    total = 0

    def art(file):
        nonlocal total
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}\.(png|webp|jpe?g)', file, re.I):
            raise ValueError('art must be a local PNG, JPEG or WebP filename')
        path = source.parent / 'art' / file
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file() or path.resolve().parent != source.parent.resolve() / 'art':
            raise ValueError('Missing or unsafe illustration: ' + file)
        n = path.stat().st_size
        total += n
        if n > 10*1024**2 or total > 48*1024**2:
            raise ValueError('Compress illustrations to <10 MB per page and <48 MB total.')
        data = path.read_bytes()
        mime = 'png' if data.startswith(b'\x89PNG\r\n\x1a\n') else 'jpeg' if data.startswith(b'\xff\xd8\xff') else 'webp' if data.startswith(b'RIFF') and data[8:12] == b'WEBP' else ''
        if not mime:
            raise ValueError('Unrecognized image: '+file)
        return 'data:image/'+mime+';base64,'+base64.b64encode(data).decode('ascii')

    def row(o, name):
        if not isinstance(o, dict):
            raise ValueError(name+' must be a page')
        r = {k: value(o, k, limit, k in ['title', 'body']) for k,limit in
             [('tag',22), ('title',26), ('body',260), ('alt',100), ('aside',90), ('position',6), ('scene',10)]}
        if r['scene'] and r['scene'] not in SCENES:
            raise ValueError(name+' has unknown scene')
        if r['position'] not in ('', 'top', 'bottom'):
            raise ValueError(name+' position must be top or bottom')
        if o.get('art'):
            r['art'] = art(value(o, 'art', 90))
        return r

    if doc.get('cover'):
        result['cover'] = art(value(doc, 'cover', 90))
    for section in ('opening', 'summary', 'future', 'ending'):
        result[section] = row(doc.get(section), section)
    result['stories'] = [row(o, 'stories[%s]' % i) for i,o in enumerate(pages)]
    template = (BASE / 'assets/reader.html').read_text(encoding='utf-8')
    for tag, v in [('__YEAR__',year), ('__NEXT__',year+1), ('__NEXT2__',year+2)]:
        template = template.replace(tag, str(v))
    if template.count('__YEAR_LETTER_DATA__') != 1:
        raise ValueError('Template invalid')
    payload = json.dumps(result, ensure_ascii=True, separators=(',',':')).replace('<',r'\u003c')
    return template.replace('<title>岁末来信</title>', '<title>'+html.escape(result['subject'])+' · '+str(year)+'</title>',1).replace('__YEAR_LETTER_DATA__',payload,1),len(pages)+4


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument('draft',type=Path)
    ap.add_argument('output',type=Path)
    args = ap.parse_args()
    if args.output.suffix.lower() != '.html':
        raise ValueError('Output must end in .html')
    code, count = compile_book(args.draft)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x',encoding='utf-8',newline='\n') as target:
        target.write(code)
    print(f'{count} pages | {args.output}', flush=True)
    try:
        from movie import export_movie
        export_movie(code, args.output.with_suffix('.mp4'))
    except (ImportError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f'MP4 not exported ({exc}). HTML is ready. Video can be made in the reader.', file=sys.stderr)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError) as e:
        sys.exit('Year Letter: '+str(e))
