import json, os, re, secrets, shutil, sys, tempfile, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / '.deps'))
try:
    import yt_dlp
    import imageio_ffmpeg
except ImportError:
    sys.exit('Missing dependencies. Run setup.bat first.')

BIND = '127.0.0.1'
PORT = 8765
TOKEN = secrets.token_urlsafe(24)
JOBS = {}
LOCK = threading.Lock()
WORK = Path(tempfile.mkdtemp(prefix='luma-convert-'))
BIN = ROOT / '.deps' / 'bin'
BIN.mkdir(parents=True, exist_ok=True)
FFMPEG = BIN / 'ffmpeg.exe'
if not FFMPEG.exists(): shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), FFMPEG)

def video_id(value):
    try:
        u = urlparse(value.strip())
        if u.scheme not in ('https', 'http') or u.username or u.password: return None
        host = (u.hostname or '').lower()
        parts = [x for x in u.path.split('/') if x]
        if host in ('youtu.be', 'www.youtu.be') and len(parts) == 1: vid = parts[0]
        elif host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'):
            if u.path == '/watch': vid = parse_qs(u.query).get('v', [''])[0]
            elif len(parts) == 2 and parts[0] in ('shorts', 'live', 'embed'): vid = parts[1]
            else: return None
        else: return None
        return vid if re.fullmatch(r'[A-Za-z0-9_-]{11}', vid) else None
    except ValueError: return None

def run_job(job_id, vid, fmt):
    directory = WORK / job_id
    directory.mkdir()
    def progress(d):
        if d.get('status') == 'downloading':
            with LOCK: JOBS[job_id]['message'] = 'Downloading from YouTube'
        elif d.get('status') == 'finished':
            with LOCK: JOBS[job_id]['message'] = 'Preparing your file'
    opts = {'outtmpl': str(directory / '%(title).120B [%(id)s].%(ext)s'), 'noplaylist': True,
            'quiet': True, 'no_warnings': True, 'ffmpeg_location': str(FFMPEG),
            'progress_hooks': [progress], 'restrictfilenames': False, 'windowsfilenames': True}
    if fmt == 'mp3':
        opts.update(format='bestaudio/best', postprocessors=[{'key':'FFmpegExtractAudio','preferredcodec':'mp3','preferredquality':'192'}])
    else:
        opts.update(format='bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b', merge_output_format='mp4', postprocessors=[{'key':'FFmpegVideoConvertor','preferedformat':'mp4'}])
    try:
        with yt_dlp.YoutubeDL(opts) as ydl: ydl.download([f'https://www.youtube.com/watch?v={vid}'])
        files = [p for p in directory.iterdir() if p.is_file() and p.suffix.lower() == '.' + fmt]
        if len(files) != 1: raise RuntimeError('The requested output could not be prepared.')
        with LOCK: JOBS[job_id].update(state='done', message='Your file is ready', filename=files[0].name)
    except Exception as e:
        msg = str(e).replace('\n', ' ').strip()
        with LOCK: JOBS[job_id].update(state='error', message=msg[:350] or 'Download failed.')

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def send_data(self, status, data, content_type='application/json; charset=utf-8', extra=None):
        if isinstance(data, (dict, list)): data = json.dumps(data).encode()
        self.send_response(status); self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data))); self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        for k,v in (extra or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(data)
    def local(self): return self.headers.get('Host') == f'{BIND}:{PORT}'
    def do_GET(self):
        if not self.local(): return self.send_data(403, b'Forbidden', 'text/plain')
        path = urlparse(self.path).path
        if path == '/':
            html = (ROOT / 'index.html').read_text(encoding='utf-8').replace('__TOKEN__', TOKEN)
            return self.send_data(200, html.encode(), 'text/html; charset=utf-8')
        if path in ('/app.js','/style.css'):
            return self.send_data(200, (ROOT / path[1:]).read_bytes(), 'text/javascript; charset=utf-8' if path.endswith('.js') else 'text/css; charset=utf-8')
        match = re.fullmatch(r'/api/jobs/([a-f0-9]{32})(/file)?', path)
        if match:
            job_id, filepart = match.groups()
            with LOCK: job = JOBS.get(job_id, {}).copy()
            if not job: return self.send_data(404, {'error':'Not found'})
            if not filepart: return self.send_data(200, {k:v for k,v in job.items() if k != 'filename'})
            if job.get('state') != 'done': return self.send_data(404, {'error':'File not ready'})
            file = WORK / job_id / job['filename']
            from urllib.parse import quote
            self.send_response(200); self.send_header('Content-Type','application/octet-stream')
            self.send_header('Content-Length', str(file.stat().st_size)); self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(file.name)); self.send_header('X-Content-Type-Options','nosniff'); self.end_headers()
            try:
                with file.open('rb') as f: shutil.copyfileobj(f, self.wfile)
            except (BrokenPipeError, ConnectionResetError): pass
            return
        if path.startswith('/api/'):
            return self.send_data(404, {'error':'Not found'})
        page = '''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Page not found</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b0b0c;color:#f5f5f5;font:16px system-ui,sans-serif}main{padding:32px}h1{font-size:clamp(2rem,6vw,3rem);margin:0 0 12px}p{color:#adadaf}a{color:#ff9f8c}a:focus-visible{outline:2px solid #ff9f8c;outline-offset:4px}</style></head><body><main><h1>Page not found</h1><p>This page doesn't exist.</p><a href="/">Back to converter</a></main></body></html>'''
        return self.send_data(404, page.encode('utf-8'), 'text/html; charset=utf-8')
    def do_POST(self):
        if not self.local() or self.headers.get('Origin') != f'http://{BIND}:{PORT}' or self.headers.get('X-Luma-Token') != TOKEN:
            return self.send_data(403, {'error':'Forbidden'})
        if self.path != '/api/jobs': return self.send_data(404, {'error':'Not found'})
        try:
            size = int(self.headers.get('Content-Length','0'))
            if not 0 < size <= 4096: raise ValueError()
            body = json.loads(self.rfile.read(size)); vid = video_id(body.get('url','')); fmt = body.get('format')
            if not vid or fmt not in ('mp3','mp4'): raise ValueError()
        except (ValueError, TypeError, AttributeError): return self.send_data(400, {'error':'Enter a valid YouTube video or Shorts link.'})
        with LOCK:
            if sum(j['state'] == 'working' for j in JOBS.values()) >= 2: return self.send_data(429, {'error':'Two downloads are already running.'})
            job_id = secrets.token_hex(16); JOBS[job_id] = {'state':'working', 'message':'Connecting to YouTube'}
        threading.Thread(target=run_job, args=(job_id,vid,fmt), daemon=True).start()
        return self.send_data(202, {'id':job_id})

if __name__ == '__main__':
    server = ThreadingHTTPServer((BIND,PORT), Handler)
    print(f'Converter is ready at http://{BIND}:{PORT}', flush=True)
    if '--no-browser' not in sys.argv: threading.Timer(0.7, lambda: webbrowser.open(f'http://{BIND}:{PORT}')).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close(); shutil.rmtree(WORK, ignore_errors=True)
