import json
import random
import sys
import webbrowser
import threading
import time
from pathlib import Path

import webview

import bili_core
import download_log
import xhs_download as core

BASE = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
COOKIE_FILE = BASE / 'xhs_cookie.txt'
BILI_COOKIE_FILE = BASE / 'bili_cookie.txt'
WEB_DIR = Path(getattr(sys, '_MEIPASS', BASE)) / 'web'
INDEX = WEB_DIR / 'index.html'
_WINDOW = None
_PREVIEW_CACHE = {}
XHS_QUALITY = {'0': None, '1': 1080, '2': 720}
XHS_QUALITY_LABEL = {'0': '最高画质', '1': '1080P', '2': '720P'}


class EmitWriter:
    def __init__(self, emit):
        self.emit = emit
        self.buffer = ''

    def write(self, text):
        self.buffer += text
        while '\n' in self.buffer:
            line, self.buffer = self.buffer.split('\n', 1)
            if line.strip():
                self.emit(line)

    def flush(self):
        pass


class Api:
    def __init__(self):
        self.running = False

    def emit(self, text):
        if _WINDOW:
            _WINDOW.evaluate_js(f'window.onLog({json.dumps(str(text))})')

    def progress(self, page, percent, detail):
        if _WINDOW:
            _WINDOW.evaluate_js(
                f'window.onProgress({json.dumps(page)}, {json.dumps(percent)}, {json.dumps(str(detail))})'
            )

    def reset_progress(self, page):
        if _WINDOW:
            _WINDOW.evaluate_js(f'window.onProgress({json.dumps(page)}, -1, "准备中…")')

    def open_logs(self):
        return download_log.open_dir()

    def open_url(self, url):
        webbrowser.open(url)

    def busy(self):
        if _WINDOW:
            _WINDOW.evaluate_js('window.onBusy(true)')

    def idle(self):
        if _WINDOW:
            _WINDOW.evaluate_js('window.onBusy(false)')

    def default_dir(self):
        return str(BASE)

    def cookie_status(self):
        if COOKIE_FILE.exists() and COOKIE_FILE.read_text(encoding='utf-8').strip():
            return '已配置'
        return '未配置'

    def save_cookie(self, value):
        value = (value or '').strip()
        if 'web_session=' not in value:
            return 'Cookie 里没有 web_session，请复制浏览器里整行 Cookie 值'
        COOKIE_FILE.write_text(value, encoding='utf-8')
        return 'ok'

    def bili_cookie_status(self):
        if BILI_COOKIE_FILE.exists() and BILI_COOKIE_FILE.read_text(encoding='utf-8').strip():
            return '已配置'
        return '未配置'

    def save_bili_cookie(self, value):
        value = (value or '').strip()
        if 'SESSDATA=' not in value:
            return 'Cookie 里没有 SESSDATA，请复制浏览器里整行 Cookie 值'
        BILI_COOKIE_FILE.write_text(value, encoding='utf-8')
        return 'ok'

    def preview_xhs(self, url):
        url = (url or '').strip()
        if not url:
            return {'error': '请先粘贴笔记链接'}
        if self.cookie_status() != '已配置':
            return {'error': '请先到设置页更新 Cookie'}
        try:
            note = core.parse_note(url, COOKIE_FILE.read_text(encoding='utf-8').strip())
            if not note:
                return {'error': '作品不存在或链接已失效'}
            images = core.image_previews(note)
            if not images:
                return {'error': '这条笔记没有图片，可能是一条视频笔记'}
            _PREVIEW_CACHE[url] = (time.time(), note)
            return {
                'title': note.get('title') or note.get('noteId') or 'xhs',
                'noteId': note.get('noteId') or '',
                'count': len(images),
                'images': images,
            }
        except Exception as error:
            return {'error': str(error)[:200]}

    def choose_dir(self, current):
        try:
            result = _WINDOW.create_file_dialog(webview.FOLDER_DIALOG, directory=current or str(BASE))
            if result:
                return result[0]
        except Exception:
            pass
        return current or str(BASE)

    def start_xhs(self, urls_text, out_dir, attempts, images_only, image_range='', quality='0'):
        if self.running:
            return '有任务正在运行'
        urls = [line.strip() for line in (urls_text or '').splitlines() if line.strip()]
        if not urls:
            return '请先粘贴笔记链接'
        if self.cookie_status() != '已配置':
            return '请先到设置页更新 Cookie'
        out = Path(out_dir or BASE)
        attempts = int(attempts or 15)
        images_only = bool(images_only)
        image_range = (image_range or '').strip()
        quality = str(quality or '0')
        max_width = XHS_QUALITY.get(quality)
        cookie = COOKIE_FILE.read_text(encoding='utf-8').strip()
        self.running = True
        self.busy()

        def run():
            writer = EmitWriter(self.emit)
            original = sys.stdout
            sys.stdout = writer
            try:
                out.mkdir(parents=True, exist_ok=True)
                for index, url in enumerate(urls):
                    if index:
                        pause = random.uniform(4, 7)
                        self.emit(f'限速等待 {pause:.1f} 秒，避免触发风控…')
                        time.sleep(pause)
                    self.reset_progress('xhs')
                    try:
                        cached = _PREVIEW_CACHE.get(url)
                        note = None
                        if cached and time.time() - cached[0] < 300:
                            cached_pick = core.pick_video(cached[1])
                            if not cached_pick or not cached_pick.get('url') or core.is_top_quality(cached[1], cached_pick, max_width):
                                note = cached[1]
                        if note is not None:
                            pick = core.pick_video(note, max_width) or {'url': None, 'width': 0, 'height': 0, 'label': '图文笔记'}
                            self.emit('复用预览结果，不重复请求页面')
                        else:
                            note, pick, attempt = core.best_video(url, cookie, attempts, 1.5, max_width)
                            if pick.get('fallback'):
                                self.emit(f"第 {attempt} 次未等到源画质，已采用当前最高可用档：{pick['label']}")
                            else:
                                self.emit(f"第 {attempt} 次命中最高画质")
                        title = note.get('title') or note.get('noteId') or 'xhs'
                        self.emit(f"【{title}】{pick['label']}")
                        report = lambda pct, detail: self.progress('xhs', pct, detail)
                        if images_only or not pick.get('url'):
                            image_count = len(note.get('imageList') or [])
                            if image_range and image_count and image_range.lower() not in ('all', '全部'):
                                over = sorted({n for n in core.parse_image_range(image_range, 1000) if n > image_count})
                                if over:
                                    self.emit(f'提示：序号 {", ".join(map(str, over))} 超出该笔记的 {image_count} 张，已自动忽略')
                            if image_range:
                                self.emit(f'图片范围：{image_range}')
                            done = core.download_images(note, out, report, image_range)
                            if image_range and not done:
                                self.emit(f'错误：图片范围「{image_range}」没有匹配到有效图片，该笔记共 {image_count} 张')
                                download_log.record('小红书', title, '', '', '失败', f'图片范围无匹配：{image_range}')
                            for num in done:
                                name = f"{core.safe_name(title)}_{note.get('noteId', '')}_{num:02d}.jpg"
                                target = out / name
                                if target.exists():
                                    download_log.record('小红书', title, name, core.human(target.stat().st_size), '成功', '原图')
                        else:
                            name = core.safe_name(title)
                            dest = out / f"{name}_{note.get('noteId')}_{pick['width']}x{pick['height']}.mp4"
                            size = core.save(pick['url'], dest, pick['size'], report)
                            label = f"{XHS_QUALITY_LABEL.get(quality, '最高画质')} · {pick['label']}"
                            download_log.record('小红书', title, dest.name, core.human(size), '成功', label)
                    except Exception as error:
                        self.emit(f'失败：{url} -> {error}')
                        download_log.record('小红书', url, '', '', '失败', str(error)[:120])
                        time.sleep(10)
                self.progress('xhs', 100, '任务完成')
                self.emit('任务完成')
            finally:
                sys.stdout = original
                self.running = False
                self.idle()

        threading.Thread(target=run, daemon=True).start()
        return 'ok'

    def start_bili(self, urls_text, out_dir, quality):
        if self.running:
            return '有任务正在运行'
        urls = [line.strip() for line in (urls_text or '').splitlines() if line.strip()]
        if not urls:
            return '请先粘贴视频链接'
        out = Path(out_dir or BASE)
        quality = int(quality or 0)
        cookie = BILI_COOKIE_FILE.read_text(encoding='utf-8').strip() if BILI_COOKIE_FILE.exists() else ''
        self.running = True
        self.busy()

        def run():
            try:
                out.mkdir(parents=True, exist_ok=True)
                if quality in (0, 1) and 'SESSDATA=' not in cookie:
                    self.emit('提示：未配置大会员 Cookie，4K/60帧档位不可用，将退回到普通画质')
                self.emit('已启用限速：单线程、每个请求间隔 1 秒，避免触发风控')
                for index, url in enumerate(urls):
                    if index:
                        pause = random.uniform(5, 8)
                        self.emit(f'限速等待 {pause:.1f} 秒…')
                        time.sleep(pause)
                    self.reset_progress('bili')
                    try:
                        report = lambda pct, detail: self.progress('bili', pct, detail)
                        before = set(out.iterdir())
                        bili_core.download([url], out, quality, self.emit, cookie, report)
                        after = set(out.iterdir())
                        for item in sorted(after - before):
                            if item.is_file() and item.suffix.lower() in ('.mp4', '.mkv', '.webm'):
                                download_log.record('B站', item.stem, item.name, bili_core.human(item.stat().st_size),
                                                    '成功', ['4K/60帧', '1080P60', '1080P'][quality] if quality in (0, 1, 2) else '')
                    except Exception as error:
                        self.emit(f'失败：{url} -> {error}')
                        download_log.record('B站', url, '', '', '失败', str(error)[:120])
                        time.sleep(10)
                self.progress('bili', 100, '任务完成')
                self.emit('任务完成')
            except Exception as error:
                self.emit(f'任务失败：{error}')
            finally:
                self.running = False
                self.idle()

        threading.Thread(target=run, daemon=True).start()
        return 'ok'


if __name__ == '__main__':
    api = Api()
    _WINDOW = webview.create_window(
        'kkm图片视频下载器',
        str(INDEX),
        js_api=api,
        width=1040,
        height=720,
        min_size=(900, 620),
        background_color='#f5f6f8',
    )
    webview.start()
