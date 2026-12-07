import collections
import hmac
import json
import os
import re
import secrets
import signal
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / '.deps'))
try:
    import yt_dlp
except ImportError:
    sys.exit('Missing dependencies. Run Setup.bat or install requirements.txt first.')

HOSTED = os.environ.get('RENDER', '').lower() == 'true'
BIND = '0.0.0.0' if HOSTED else '127.0.0.1'
PORT = int(os.environ.get('PORT', '10000' if HOSTED else '8765'))
EXTERNAL_HOST = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '').lower().strip()
EXTRA_HOSTS = {h.strip().lower() for h in os.environ.get('ALLOWED_HOSTS', '').split(',') if h.strip()}
if HOSTED and not EXTERNAL_HOST and not EXTRA_HOSTS:
    sys.exit('Set RENDER_EXTERNAL_HOSTNAME or ALLOWED_HOSTS before starting hosted mode.')
TOKEN = secrets.token_urlsafe(32)
JOBS = {}
LOCK = threading.Lock()
REQUESTS = collections.deque()
WORK = Path(tempfile.mkdtemp(prefix='converter-'))
MAX_BYTES = 100 * 1024 * 1024
MAX_SECONDS = 15 * 60
JOB_TIMEOUT = 5 * 60
JOB_TTL = 20 * 60
MAX_WORKING = 2
RATE_LIMIT = 20
RATE_WINDOW = 10 * 60


def ffmpeg_path():
    found = shutil.which('ffmpeg')
    if found:
        return found
    try:
        import imageio_ffmpeg
    except ImportError:
        sys.exit('FFmpeg is missing. Install it or run Setup.bat.')
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    # yt-dlp recognizes an executable named ffmpeg (rather than the wheel's versioned name).
    directory = ROOT / '.deps' / 'bin'
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / ('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg')
    if not target.exists():
        shutil.copy2(exe, target)
    return str(target)


def video_id(value):
    try:
        u = urlparse(value.strip())
        if u.scheme not in ('https', 'http') or u.username or u.password:
            return None
        host = (u.hostname or '').lower()
        parts = [x for x in u.path.split('/') if x]
        if host in ('youtu.be', 'www.youtu.be') and len(parts) == 1:
            vid = parts[0]
        elif host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'):
            if u.path == '/watch':
                vid = parse_qs(u.query).get('v', [''])[0]
            elif len(parts) == 2 and parts[0] in ('shorts', 'live', 'embed'):
                vid = parts[1]
            else:
                return None
        else:
            return None
        return vid if re.fullmatch(r'[A-Za-z0-9_-]{11}', vid) else None
    except (ValueError, AttributeError):
        return None


def worker(vid, fmt, directory):
    def check_size(data):
        if data.get('downloaded_bytes', 0) > MAX_BYTES:
            raise yt_dlp.utils.DownloadError('This video is too large (100 MB limit).')

    opts = {'outtmpl': str(directory / '%(title).120B [%(id)s].%(ext)s'), 'noplaylist': True,
            'quiet': True, 'no_warnings': True, 'ffmpeg_location': ffmpeg_path(),
            'progress_hooks': [check_size], 'restrictfilenames': False, 'windowsfilenames': True,
            'max_filesize': MAX_BYTES, 'socket_timeout': 20, 'retries': 2, 'fragment_retries': 2}
    if shutil.which('node'):
        opts['js_runtimes'] = {'node': {}}
    if fmt == 'mp3':
        opts.update(format='bestaudio/best', postprocessors=[{'key': 'FFmpegExtractAudio', 'preferredcodec': 'mp3', 'preferredquality': '192'}])
    else:
        opts.update(format='bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b', merge_output_format='mp4',
                    postprocessors=[{'key': 'FFmpegVideoConvertor', 'preferedformat': 'mp4'}])
    url = f'https://www.youtube.com/watch?v={vid}'
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if not info or info.get('is_live') or info.get('live_status') in ('is_live', 'is_upcoming'):
            raise ValueError('This video is unavailable or live.')
        duration = info.get('duration')
        if duration is None or duration > MAX_SECONDS:
            raise ValueError('Video must be 15 minutes or shorter.')
        ydl.download([url])
    files = [p for p in directory.iterdir() if p.is_file() and p.suffix.lower() == '.' + fmt]
    if len(files) != 1 or files[0].stat().st_size == 0:
        raise ValueError('The requested file could not be prepared.')
    if files[0].stat().st_size > MAX_BYTES:
        raise ValueError('The finished file is too large (100 MB limit).')


def friendly_error(message):
    text = message.lower()
    if '15 minutes' in text:
        return 'Video must be 15 minutes or shorter.'
    if 'too large' in text or 'larger than max-filesize' in text:
        return 'This file exceeds the 100 MB limit.'
    if 'sign in' in text or 'bot' in text:
        return 'YouTube blocked this request. Try another video or try again later.'
    if '429' in text or 'too many requests' in text or 'rate limit' in text:
        return 'YouTube is rate limiting requests. Try again later.'
    if 'private' in text or 'unavailable' in text or 'not available' in text:
        return 'This video is unavailable or private.'
    return 'Could not convert this video. Try another link or try again later.'


def run_job(job_id, vid, fmt):
    directory = WORK / job_id
    directory.mkdir()
    try:
        env = os.environ.copy()
        env['PYTHONPATH'] = str(ROOT / '.deps') + os.pathsep + env.get('PYTHONPATH', '')
        process = subprocess.Popen([sys.executable, str(ROOT / 'server.py'), '--worker', vid, fmt, str(directory)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                                   encoding='utf-8', errors='replace', env=env,
                                   start_new_session=(os.name != 'nt'))
        try:
            _, stderr = process.communicate(timeout=JOB_TIMEOUT)
        except subprocess.TimeoutExpired:
            if os.name != 'nt':
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            process.communicate()
            raise
        if process.returncode:
            raise ValueError(friendly_error(stderr[-6000:]))
        files = [p for p in directory.iterdir() if p.is_file() and p.suffix.lower() == '.' + fmt]
        if len(files) != 1:
            raise ValueError('Could not prepare this file.')
        with LOCK:
            JOBS[job_id].update(state='done', message='Your file is ready', filename=files[0].name, finished=time.time())
    except subprocess.TimeoutExpired:
        with LOCK:
            JOBS[job_id].update(state='error', message='Conversion timed out. Try a shorter video.', finished=time.time())
        shutil.rmtree(directory, ignore_errors=True)
    except Exception as exc:
        with LOCK:
            JOBS[job_id].update(state='error', message=friendly_error(str(exc)), finished=time.time())
        shutil.rmtree(directory, ignore_errors=True)


def cleanup_jobs(now=None):
    now = time.time() if now is None else now
    expired = []
    with LOCK:
        for job_id, job in list(JOBS.items()):
            if job.get('finished') and now - job['finished'] >= JOB_TTL and not job.get('downloads', 0):
                expired.append(job_id)
                del JOBS[job_id]
    for job_id in expired:
        shutil.rmtree(WORK / job_id, ignore_errors=True)


def cleanup_loop():
    while True:
        time.sleep(60)
        cleanup_jobs()


def valid_host(host):
    if HOSTED:
        return host.lower() in ({EXTERNAL_HOST} | EXTRA_HOSTS)
    return host.lower() == f'127.0.0.1:{PORT}'


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_data(self, status, data, content_type='application/json; charset=utf-8', extra=None):
        if isinstance(data, (dict, list)):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def is_valid_host(self):
        return valid_host(self.headers.get('Host', ''))

    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/health':
            return self.send_data(200, {'status': 'ok'})
        if not self.is_valid_host():
            return self.send_data(403, {'error': 'Forbidden'})
        if path == '/':
            html = (ROOT / 'index.html').read_text(encoding='utf-8').replace('__TOKEN__', TOKEN)
            return self.send_data(200, html.encode(), 'text/html; charset=utf-8')
        static_types = {'/app.js': 'text/javascript; charset=utf-8', '/style.css': 'text/css; charset=utf-8',
                        '/robots.txt': 'text/plain; charset=utf-8', '/sitemap.xml': 'application/xml; charset=utf-8'}
        if path in static_types:
            content_type = static_types[path]
            return self.send_data(200, (ROOT / path[1:]).read_bytes(), content_type)
        match = re.fullmatch(r'/api/jobs/([a-f0-9]{32})(/file)?', path)
        if match:
            job_id, filepart = match.groups()
            cleanup_jobs()
            with LOCK:
                job = JOBS.get(job_id)
                if not job:
                    return self.send_data(404, {'error': 'This download has expired. Please try again.'})
                if not filepart:
                    return self.send_data(200, {k: job[k] for k in ('state', 'message')})
                if job['state'] != 'done':
                    return self.send_data(404, {'error': 'File not ready'})
                filename = job['filename']
                job['downloads'] = job.get('downloads', 0) + 1
            try:
                file = WORK / job_id / filename
                with file.open('rb') as stream:
                    self.send_response(200)
                    self.send_header('Content-Type', 'audio/mpeg' if file.suffix.lower() == '.mp3' else 'video/mp4')
                    self.send_header('Content-Length', str(file.stat().st_size))
                    self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(filename))
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.end_headers()
                    shutil.copyfileobj(stream, self.wfile)
            except (BrokenPipeError, ConnectionResetError):
                pass
            except FileNotFoundError:
                self.send_data(404, {'error': 'This download has expired. Please try again.'})
            finally:
                with LOCK:
                    if job_id in JOBS:
                        JOBS[job_id]['downloads'] -= 1
            return
        if path.startswith('/api/'):
            return self.send_data(404, {'error': 'Not found'})
        page = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>Page not found</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b0b0c;color:#f5f5f5;font:16px system-ui,sans-serif}main{padding:32px}h1{font-size:clamp(2rem,6vw,3rem);margin:0 0 12px}p{color:#adadaf}a{color:#ff9f8c}a:focus-visible{outline:2px solid #ff9f8c;outline-offset:4px}</style></head><body><main><h1>Page not found</h1><p>This page doesn't exist.</p><a href="/">Back to converter</a></main></body></html>'''
        return self.send_data(404, page.encode(), 'text/html; charset=utf-8')

    def do_POST(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 4096:
                raise ValueError()
        except ValueError:
            self.close_connection = True
            return self.send_data(400, {'error': 'Invalid request size.'})
        self.connection.settimeout(10)
        try:
            raw = self.rfile.read(size)
        except (TimeoutError, ConnectionError):
            self.close_connection = True
            return
        host = self.headers.get('Host', '')
        expected_origin = ('https://' if HOSTED else 'http://') + host
        if not self.is_valid_host() or self.headers.get('Origin') != expected_origin or not hmac.compare_digest(self.headers.get('X-Luma-Token', ''), TOKEN):
            return self.send_data(403, {'error': 'Forbidden'})
        if self.path != '/api/jobs':
            return self.send_data(404, {'error': 'Not found'})
        try:
            body = json.loads(raw)
            vid, fmt = video_id(body.get('url', '')), body.get('format')
            if not vid or fmt not in ('mp3', 'mp4'):
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            return self.send_data(400, {'error': 'Enter a valid YouTube video or Shorts link.'})
        cleanup_jobs()
        now = time.time()
        with LOCK:
            while REQUESTS and REQUESTS[0] <= now - RATE_WINDOW:
                REQUESTS.popleft()
            if len(REQUESTS) >= RATE_LIMIT:
                return self.send_data(429, {'error': 'Too many requests. Please try again later.'}, extra={'Retry-After': '600'})
            if sum(j['state'] == 'working' for j in JOBS.values()) >= MAX_WORKING:
                return self.send_data(429, {'error': 'The converter is busy. Please try again shortly.'}, extra={'Retry-After': '30'})
            REQUESTS.append(now)
            job_id = secrets.token_hex(16)
            JOBS[job_id] = {'state': 'working', 'message': 'Downloading from YouTube'}
        threading.Thread(target=run_job, args=(job_id, vid, fmt), daemon=True).start()
        return self.send_data(202, {'id': job_id})


if __name__ == '__main__':
    if len(sys.argv) == 5 and sys.argv[1] == '--worker':
        try:
            worker(sys.argv[2], sys.argv[3], Path(sys.argv[4]))
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            sys.exit(1)
        sys.exit(0)
    ffmpeg_path()
    threading.Thread(target=cleanup_loop, daemon=True).start()
    server = ThreadingHTTPServer((BIND, PORT), Handler)
    print(f'Converter listening on {BIND}:{PORT}', flush=True)
    if not HOSTED and '--no-browser' not in sys.argv:
        threading.Timer(.7, lambda: webbrowser.open(f'http://127.0.0.1:{PORT}')).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        shutil.rmtree(WORK, ignore_errors=True)
