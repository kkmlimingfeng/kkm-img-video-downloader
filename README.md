# kkm 图片视频下载器

Windows 桌面下载工具，支持小红书原图 / 4K 视频与 B 站高清视频。界面使用 HTML + CSS + JS，桌面端由 pywebview（WebView2）承载；同一套前端也可改造成网页。

## 功能

- 小红书：解析页面 `window.__INITIAL_STATE__`，支持画质偏好（最高 / 1080P / 720P），最高档自动匹配源视频（含 4K / 2160×3840）；多图笔记支持按序号范围或缩略图预览勾选下载原图。
- 多图筛选：按序号下载（`1`、`1,3,5`、`2-8`），或先预览缩略图再勾选下载。
- B 站：通过 yt-dlp 解析，DASH 音视频自动合并为 MP4；支持 4K / 1080P60（需大会员 Cookie）。默认选 H.264 视频 + AAC 音频，兼容 iPhone / iPad 等苹果设备。
- 下载进度实时显示，按日期写入 `logs/YYYY-MM-DD.log`。
- 内置请求间隔、任务间隔与失败退避，降低触发风控的概率。

## 目录结构

```
kkm-downloader/
├── web_app.py        # pywebview 入口、任务线程、前后端接口
├── xhs_download.py   # 小红书解析与下载
├── bili_core.py      # B 站 yt-dlp 下载与合并
├── download_log.py   # 按日期记录下载结果
├── web/              # 前端页面
│   ├── index.html
│   ├── app.js
│   └── style.css
└── ffmpeg.exe        # 运行时需要，仓库不包含，见打包章节
```

## 使用

### 直接运行

从 [Releases 页面](https://github.com/kkmlimingfeng/kkm-img-video-downloader/releases) 下载 Windows 单文件 exe（`kkm-downloader.exe`），双击运行，无需安装 Python 或任何依赖。首次使用需在「设置」页填写对应平台的 Cookie。

### 从源码运行

需要 Python 3.10+，安装依赖：

```bash
pip install pywebview yt-dlp imageio-ffmpeg
```

准备 ffmpeg：

```bash
python -c "import shutil, imageio_ffmpeg; shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(), 'ffmpeg.exe')"
```

启动：

```bash
python web_app.py
```

### 配置 Cookie

两个平台都使用本机浏览器的登录态：

1. 浏览器登录小红书网页版（www.xiaohongshu.com）或 B 站网页版（www.bilibili.com）。
2. 按 F12 打开开发者工具，切到「网络 / Network」标签。
3. 刷新页面，点任意一个目标站点的请求。
4. 在「标头 / Headers」里找到 Cookie，复制整行值。
5. 粘贴到程序「设置」页并保存。

小红书未配置 Cookie 时只能拿到 720P；B 站未配置时通常到 1080P，4K / 1080P60 / HDR 需要含 SESSDATA 的大会员 Cookie。

Cookie 只保存在本机 exe 同目录，仓库不会包含，不要发给别人。

### 打包单文件 exe

```bash
python -m PyInstaller --onefile --noconsole --clean --name kkm-downloader --add-data "web;web" --add-binary "ffmpeg.exe;." web_app.py
```

产物在 `dist/kkm-downloader.exe`。

## 合规说明

程序仅供个人备份自己有权访问的内容。Cookie 含个人登录态，程序不会上传；请遵守平台服务条款，不要用于批量采集或分发受版权保护的内容。
