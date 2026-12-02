import sys
import time
import webbrowser
from pathlib import Path

BASE = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
LOG_DIR = BASE / 'logs'


def log_path():
    return LOG_DIR / f'{time.strftime("%Y-%m-%d")}.log'


def record(platform, title, filename, size='', status='成功', note=''):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y-%m-%d %H:%M:%S')
    fields = [stamp, platform, status, title, filename, size, note]
    line = ' | '.join(str(f).replace('|', '/').replace('\n', ' ') for f in fields)
    with log_path().open('a', encoding='utf-8') as f:
        f.write(line + '\n')
    return line


def open_dir():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    try:
        webbrowser.open(LOG_DIR.resolve().as_uri())
    except Exception:
        pass
    return str(LOG_DIR)


def recent(limit=200):
    path = log_path()
    if not path.exists():
        return []
    lines = path.read_text(encoding='utf-8').splitlines()
    return lines[-limit:]
