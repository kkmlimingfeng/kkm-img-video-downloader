import argparse
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
PAGE_HEADERS = {
    'User-Agent': UA,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9',
    'Referer': 'https://www.xiaohongshu.com/',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'same-origin',
}
CDN_HEADERS = {'User-Agent': UA, 'Referer': 'https://www.xiaohongshu.com/'}


def load_cookie(path):
    value = os.environ.get('XHS_COOKIE', '').strip()
    if value:
        return value
    p = Path(path)
    if p.exists():
        value = p.read_text(encoding='utf-8').strip()
        if value:
            return value
    raise SystemExit('未找到 Cookie：请写入 xhs_cookie.txt，或设置环境变量 XHS_COOKIE')


def note_id_from_url(url):
    match = re.search(r'/(?:explore|discovery/item)/([0-9a-f]{24})', url)
    if not match:
        raise ValueError(f'链接里找不到作品 ID：{url}')
    return match.group(1)


def parse_note(url, cookie):
    headers = dict(PAGE_HEADERS, Cookie=cookie)
    req = urllib.request.Request(url, headers=headers)
    html = urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'ignore')
    match = re.search(r'window\.__INITIAL_STATE__\s*=\s*(\{.*?\})\s*</script>', html, re.S)
    if not match:
        raise RuntimeError('页面里没有 __INITIAL_STATE__， Cookie 可能已失效')
    raw = re.sub(r'\bundefined\b', 'null', match.group(1))
    raw = re.sub(r'\bNaN\b', 'null', raw)
    raw = re.sub(r'new\s+Map\(\s*\[\s*\]\s*\)', '{}', raw)
    raw = re.sub(r'new\s+Set\(\s*\[\s*\]\s*\)', '[]', raw)
    state = json.loads(raw)
    note_id = note_id_from_url(url)
    entry = state.get('note', {}).get('noteDetailMap', {}).get(note_id, {})
    return entry.get('note')


def pick_video(note, max_width=None):
    video = note.get('video')
    if not video:
        return {'url': None, 'width': 0, 'height': 0, 'size': None, 'label': '图文笔记'}
    origin_key = (video.get('consumer') or {}).get('originVideoKey')
    if origin_key and max_width is None:
        return {
            'url': f'https://sns-video-bd.xhscdn.com/{origin_key}',
            'width': 9999,
            'height': 9999,
            'size': None,
            'label': '原始文件',
        }
    candidates = []
    for items in video.get('media', {}).get('stream', {}).values():
        for item in items or []:
            url = item.get('masterUrl') or (item.get('backupUrls') or [None])[0]
            if not url:
                continue
            candidates.append({
                'url': url,
                'width': item.get('width') or 0,
                'height': item.get('height') or 0,
                'size': item.get('size'),
                'label': f"转码 {item.get('width')}x{item.get('height')}",
            })
    if not candidates:
        return None
    candidates.sort(key=lambda c: (c['width'], c['size'] or 0))
    if max_width:
        limited = [c for c in candidates if c['width'] <= max_width]
        return limited[-1] if limited else candidates[0]
    return candidates[-1]


def target_width(note):
    video = note.get('video') or {}
    media_v2 = video.get('mediaV2')
    if isinstance(media_v2, str):
        try:
            media_v2 = json.loads(media_v2)
        except json.JSONDecodeError:
            media_v2 = {}
    source_width = (media_v2 or {}).get('video', {}).get('width') or 0
    return min(2160, source_width or 2160)


def is_top_quality(note, pick, max_width=None):
    if not pick or not pick.get('url'):
        return False
    if pick['width'] == 0:
        return True
    want = min(max_width, target_width(note)) if max_width else target_width(note)
    return pick['width'] >= want * 0.95


def best_video(url, cookie, attempts, delay, max_width=None):
    last_error = None
    blocked = False
    for attempt in range(1, attempts + 1):
        try:
            note = parse_note(url, cookie)
            if not note:
                raise RuntimeError('作品不存在或需要重新复制分享链接')
            pick = pick_video(note, max_width)
            if pick and pick.get('url'):
                if is_top_quality(note, pick, max_width):
                    return note, pick, attempt
                if attempt >= max(3, attempts // 2):
                    fallback = dict(pick)
                    fallback['label'] = f"{pick['label']}（当前最高可用档，目标画质未返回）"
                    fallback['fallback'] = True
                    return note, fallback, attempt
        except Exception as error:
            last_error = error
            if '461' in str(error) or '412' in str(error) or 'Too Many' in str(error):
                blocked = True
        if blocked:
            time.sleep(10)
        else:
            time.sleep(delay)
    detail = last_error or '平台未返回高清流，已重试多次'
    raise RuntimeError(f'重试 {attempts} 次仍未拿到可用视频：{detail}')


def safe_name(text):
    return re.sub(r'[\\/:*?"<>|\r\n\t]+', '_', text).strip()[:80] or 'xhs'


def human(size):
    value = float(size or 0)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if value < 1024 or unit == 'GB':
            return f'{value:.0f} {unit}' if unit == 'B' else f'{value:.1f} {unit}'
        value /= 1024


def save(url, path, expected_size=None, progress=None):
    if path.exists() and (expected_size is None or path.stat().st_size == expected_size):
        print(f'  已存在，跳过：{path.name}')
        if progress:
            progress(100, f'已存在 · {human(path.stat().st_size)}')
        return path.stat().st_size
    tmp = path.with_suffix(path.suffix + '.part')
    req = urllib.request.Request(url, headers=CDN_HEADERS)
    total = 0
    done = 0
    reported = 0
    with urllib.request.urlopen(req, timeout=300) as response, open(tmp, 'wb') as output:
        total = int(response.headers.get('Content-Length') or 0) or expected_size or 0
        while True:
            chunk = response.read(256 * 1024)
            if not chunk:
                break
            output.write(chunk)
            done += len(chunk)
            if progress and (done - reported >= 512 * 1024 or (total and done >= total)):
                reported = done
                progress(done * 100 / total if total else -1,
                         f'{human(done)} / {human(total) if total else "未知"}')
    actual = tmp.stat().st_size
    if expected_size and actual != expected_size:
        print(f'  警告：实际 {actual} 字节，元数据 {expected_size} 字节', file=sys.stderr)
    tmp.replace(path)
    if progress:
        progress(100, f'完成 · {human(actual)}')
    print(f'  保存：{path.name}（{actual} 字节）')
    return actual


def parse_image_range(text, total):
    raw = (text or '').strip()
    if not raw or raw.lower() in ('all', '全部'):
        return list(range(1, total + 1))
    raw = raw.replace('，', ',').replace('、', ',').replace('；', ',').replace(';', ',')
    raw = raw.replace('－', '-').replace('—', '-').replace('–', '-').replace('～', '-').replace('~', '-')
    raw = raw.replace('第', '').replace('张', '')
    picked = []
    for part in raw.split(','):
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            left, right = part.split('-', 1)
            try:
                start, end = int(left), int(right)
            except ValueError:
                continue
            if start > end:
                start, end = end, start
            for num in range(max(1, start), min(total, end) + 1):
                if num not in picked:
                    picked.append(num)
        else:
            try:
                num = int(part)
            except ValueError:
                continue
            if 1 <= num <= total and num not in picked:
                picked.append(num)
    return picked


def image_previews(note):
    result = []
    for index, image in enumerate(note.get('imageList') or [], 1):
        file_id = str(image.get('fileId') or '').lstrip('/')
        thumb = image.get('urlPre') or image.get('urlDefault') or image.get('url') or ''
        if thumb:
            thumb = thumb.replace('http://', 'https://', 1)
        elif file_id:
            thumb = f'https://ci.xiaohongshu.com/{file_id}?imageView2/2/w/320/format/jpg'
        result.append({
            'index': index,
            'thumb': thumb,
            'width': image.get('width') or 0,
            'height': image.get('height') or 0,
            'live': bool(image.get('livePhoto')),
        })
    return result


def download_images(note, out_dir, progress=None, image_range=None):
    images = note.get('imageList') or []
    if not images:
        print('  这不是图文笔记，没有图片')
        return []
    selected = parse_image_range(image_range, len(images))
    if not selected:
        print('  图片范围没有匹配到任何图片', file=sys.stderr)
        return []
    title = safe_name(note.get('title') or note.get('noteId') or 'xhs')
    done = []
    for step, index in enumerate(selected, 1):
        image = images[index - 1]
        file_id = str(image.get('fileId') or '').lstrip('/')
        original = image.get('urlDefault') or image.get('url') or image.get('urlPre') or ''
        info_urls = [item.get('url') for item in image.get('infoList', []) if item.get('url')]
        candidates = []
        if file_id:
            candidates.append(f'https://ci.xiaohongshu.com/{file_id}?imageView2/2/w/0/format/jpg')
            candidates.append(f'https://sns-img-qc.xhscdn.com/{file_id}')
        token_match = re.search(r'/([0-9a-zA-Z]+)(?:![^/?]*)?(?:\?.*)?$', original)
        if token_match:
            candidates.append(f"https://ci.xiaohongshu.com/{token_match.group(1)}?imageView2/2/w/0/format/jpg")
        candidates.extend(url.split('!')[0] for url in info_urls)
        if original:
            candidates.append(original.split('!')[0])
        out = out_dir / f'{title}_{note.get("noteId", "")}_{index:02d}.jpg'
        last_error = None
        for candidate in candidates:
            try:
                save(candidate, out)
                done.append(index)
                if progress:
                    progress(step * 100 / len(selected), f'第 {index}/{len(images)} 张 · {safe_name(title)}')
                break
            except Exception as error:
                last_error = error
        else:
            print(f'  第 {index} 张下载失败：{last_error}', file=sys.stderr)
    return done


def main():
    parser = argparse.ArgumentParser(description='下载小红书笔记的最高画质视频或原图')
    parser.add_argument('urls', nargs='*', help='小红书笔记链接，可传多个')
    parser.add_argument('--out', default=str(Path(__file__).resolve().parent), help='保存目录')
    parser.add_argument('--cookie-file', default=str(Path(__file__).resolve().parent / 'xhs_cookie.txt'), help='Cookie 文件')
    parser.add_argument('--attempts', type=int, default=15, help='最高画质重试次数')
    parser.add_argument('--images', action='store_true', help='下载图文笔记的原图')
    parser.add_argument('--range', default='', help='图片序号，如 1,3,5-8；留空下载全部')
    parser.add_argument('--quality', type=int, choices=(0, 1080, 720), default=0, help='视频宽度上限：0 最高，1080，720')
    args = parser.parse_args()

    if not args.urls:
        parser.print_help()
        return

    cookie = load_cookie(args.cookie_file)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    for url in args.urls:
        try:
            note, pick, attempt = best_video(url, cookie, args.attempts, 0.7, args.quality or None)
            print(f"{note.get('title') or note.get('noteId')}：{pick['label']}（第 {attempt} 次命中）")
            if not args.images and pick.get('url'):
                name = safe_name(note.get('title') or note.get('noteId') or 'xhs')
                out = out_dir / f"{name}_{note.get('noteId')}_{pick['width']}x{pick['height']}.mp4"
                save(pick['url'], out, pick['size'])
            else:
                download_images(note, out_dir, image_range=args.range)
        except Exception as error:
            print(f'失败：{url}\n  {error}', file=sys.stderr)


if __name__ == '__main__':
    main()
