import sys
import time
from http.cookiejar import MozillaCookieJar
from pathlib import Path

from yt_dlp import YoutubeDL

BASE = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
FFMPEG = Path(getattr(sys, '_MEIPASS', BASE)) / 'ffmpeg.exe'


def write_cookie_file(cookie, path):
    jar = MozillaCookieJar(str(path))
    for item in (cookie or '').split(';'):
        if '=' not in item:
            continue
        name, _, value = item.partition('=')
        name, value = name.strip(), value.strip()
        if not name:
            continue
        jar.set_cookie(self_cookie(name, value))
    jar.save(ignore_discard=True, ignore_expires=True)


def self_cookie(name, value):
    from http.cookiejar import Cookie
    return Cookie(0, name, value, None, False, '.bilibili.com', True, False,
                  '/', True, False, time.time() + 31536000, False, None, None, {})


NOISE = ('Deprecated Feature:', 'Passing cookies as a header')


class EmitLogger:
    def __init__(self, emit):
        self.emit = emit

    def _emit(self, message, prefix=''):
        if not message or any(token in message for token in NOISE):
            return
        if message.startswith('[download]'):
            return
        self.emit(prefix + message)

    def debug(self, message):
        self._emit(message)

    def info(self, message):
        self._emit(message)

    def warning(self, message):
        self._emit(message, '警告：')

    def error(self, message):
        self._emit(message, '错误：')


def human(size):
    value = float(size or 0)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if value < 1024 or unit == 'GB':
            return f'{value:.0f} {unit}' if unit == 'B' else f'{value:.1f} {unit}'
        value /= 1024


def download(urls, out_dir, quality, emit, cookie='', progress=None):
    formats = [
        'bestvideo[vcodec^=avc1]+bestaudio[acodec^=mp4a]/bestvideo+bestaudio/best',
        'bestvideo[height<=1920][fps>=60][vcodec^=avc1]+bestaudio[acodec^=mp4a]/bestvideo[height<=1920][fps>=60]+bestaudio/bestvideo[height<=1920]+bestaudio/best[height<=1920]/best',
        'bestvideo[height<=1920][vcodec^=avc1]+bestaudio[acodec^=mp4a]/bestvideo[height<=1920]+bestaudio/best[height<=1920]/best',
    ]
    options = {
        'outtmpl': str(out_dir / '%(title)s [%(id)s].%(ext)s'),
        'format': formats[quality] if 0 <= quality < len(formats) else formats[0],
        'noplaylist': False,
        'continuedl': True,
        'retries': 5,
        'concurrent_fragments': 1,
        'sleep_requests': 1.0,
        'sleep_between_fragments': 1.0,
        'merge_output_format': 'mp4',
        'postprocessor_args': {'ffmpeg': ['-movflags', '+faststart']},
        'logger': EmitLogger(emit),
        'quiet': False,
        'no_warnings': False,
    }
    if progress:
        def hook(info):
            status = info.get('status')
            if status == 'downloading':
                total = info.get('total_bytes') or info.get('total_bytes_estimate') or 0
                done = info.get('downloaded_bytes') or 0
                percent = done * 100 / total if total else -1
                progress(percent, f'{human(done)} / {human(total) if total else "估算中"}')
            elif status == 'finished':
                progress(100, '下载完成，正在合并' if FFMPEG.exists() else '下载完成')
        options['progress_hooks'] = [hook]
    if FFMPEG.exists():
        options['ffmpeg_location'] = str(FFMPEG)
    emit('优先选择 H.264 视频 + AAC 音频，兼容苹果设备')
    if cookie and cookie.strip():
        cookie_file = out_dir / '.bili_cookies.txt'
        write_cookie_file(cookie, cookie_file)
        options['cookiefile'] = str(cookie_file)
    with YoutubeDL(options) as ydl:
        ydl.download(list(urls))
