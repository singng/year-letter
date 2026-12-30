"""Render the compiled public pages locally, with a disposable browser profile."""
import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


def browser_path():
    for cmd in ('chromium', 'chromium-browser', 'google-chrome', 'chrome', 'msedge'):
        if shutil.which(cmd):
            return shutil.which(cmd)
    for root in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
        if os.environ.get(root):
            for exe in ('Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe'):
                path = Path(os.environ[root]) / exe
                if path.is_file():
                    return str(path)
    for name in ('Google Chrome', 'Chromium', 'Microsoft Edge'):
        path = Path('/Applications') / (name+'.app') / 'Contents/MacOS' / name
        if path.is_file():
            return str(path)


# Only runs in the temporary copy. Reuse the reader's layout and timing.
RENDER = """
;(async()=>{
 // Wait for real load events before the headless browser can finish its virtual clock.
 await Promise.all(Object.keys(sources).map(key=>new Promise((resolve,reject)=>{
   const im=load(key)
   if(im.complete&&im.naturalWidth){resolve();return}
   im.addEventListener('load',resolve,{once:true})
   im.addEventListener('error',reject,{once:true})
 })))
 await document.fonts.ready
 const shots=[]
 for(const {page,seconds} of moviePlan){
   const canvas=await filmPage(page,1080)
   shots.push([seconds,canvas.toDataURL('image/jpeg',.98).split(',')[1]])
   canvas.width=0
 }
 document.body.replaceChildren()
 document.body.textContent='FRAMES_START'+JSON.stringify(shots)+'FRAMES_END'
})()
"""


def export_movie(code, output):
    if output.exists():
        raise FileExistsError('Use a new output name. Existing MP4 preserved.')
    chrome, ffmpeg = browser_path(), shutil.which('ffmpeg')
    if not chrome or not ffmpeg:
        raise OSError('Local Chrome/Edge/Chromium and FFmpeg required for MP4.')
    score = re.search(r'<audio [^>]*id="score"[^>]*src="data:audio/mpeg;base64,([^"]+)"', code)
    if not score:
        raise ValueError('Embedded score unavailable.')
    with tempfile.TemporaryDirectory(prefix='year-letter-') as scratch:
        root = Path(scratch)
        page = root / 'render.html'
        prefix, end, suffix = code.rpartition('</script>')
        if not end:
            raise ValueError('Missing reader script.')
        page.write_text(prefix+RENDER+end+suffix, encoding='utf-8')
        result = subprocess.run([
            chrome, '--headless', '--no-first-run', '--disable-background-networking',
            '--disable-sync', '--user-data-dir='+str(root/'profile'), '--dump-dom',
            '--virtual-time-budget=15000', page.as_uri()
        ], capture_output=True, timeout=110, check=True)
        match = re.search(rb'FRAMES_START(\[\[.*?\]\])FRAMES_END', result.stdout)
        if not match:
            raise ValueError('Could not render the video frames.')
        shots = json.loads(match[1])
        if not shots or len(shots) < 6:
            raise ValueError('Incomplete movie frame set.')
        (root/'score.mp3').write_bytes(base64.b64decode(score[1], validate=True))
        args = [ffmpeg, '-nostdin', '-loglevel', 'error', '-filter_complex_threads', '2']
        graph, total = [], 0
        for i, (seconds, jpeg) in enumerate(shots):
            (root/f'{i}.jpg').write_bytes(base64.b64decode(jpeg, validate=True))
            args.extend(['-threads', '1', '-framerate', '24', '-i', f'{i}.jpg'])
            graph.append(f'[{i}:v]format=yuv420p,loop=loop=-1:size=1:start=0,'
                         f'trim=duration={seconds+0.5},settb=AVTB,setpts=N/(24*TB)[s{i}]')
            if i:
                prev = 's0' if i == 1 else f'm{i-1}'
                graph.append(f'[{prev}][s{i}]xfade=transition=fade:duration=0.5:offset={total-0.5}[m{i}]')
            total += seconds
        n = len(shots)
        graph.append(f'[m{n-1}]fps=24,format=yuv420p[video]')
        graph.append(f'[{n}:a]atrim=duration={total},afade=t=out:st={total-4}:d=4[audio]')
        args += ['-stream_loop', '-1', '-i', 'score.mp3', '-filter_complex', ';'.join(graph),
                 '-map', '[video]', '-map', '[audio]', '-t', str(total), '-c:v', 'libx264',
                 '-threads', '4', '-preset', 'veryfast', '-crf', '17', '-c:a', 'aac',
                 '-b:a', '160k', '-movflags', '+faststart', 'film.mp4']
        subprocess.run(args, cwd=root, timeout=max(120, total*3), check=True)
        with (root/'film.mp4').open('rb') as src, output.open('xb') as dst:
            shutil.copyfileobj(src, dst)
        print(f'{total}s | {output}')
