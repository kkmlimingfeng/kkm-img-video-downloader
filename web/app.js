let activeLog = null;
let busy = false;
let previewData = null;

const pages = {
  xhs: { title: '小红书下载', sub: '高清视频与原图，自动挑选最高画质', log: 'xhs-log' },
  bili: { title: 'B 站下载', sub: 'yt-dlp 解析，单文件最高画质', log: 'bili-log' },
  settings: { title: '设置', sub: 'Cookie 与下载偏好', log: null },
  about: { title: '关于', sub: '版本与使用说明', log: null },
};

function $(id) { return document.getElementById(id); }
function api() { return window.pywebview.api; }

function openExternal(url, event) {
  if (event) event.preventDefault();
  if (window.pywebview && window.pywebview.api && window.pywebview.api.open_url) {
    window.pywebview.api.open_url(url);
  } else {
    window.open(url, '_blank');
  }
}

function switchPage(name) {
  const info = pages[name];
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  $('page-' + name).classList.add('active');
  document.querySelectorAll('.nav-item').forEach(b => b.classList.toggle('active', b.dataset.page === name));
  $('page-title').textContent = info.title;
  $('page-sub').textContent = info.sub;
  activeLog = info.log ? $(info.log) : null;
}

function appendLog(text) {
  const target = activeLog || $('xhs-log');
  const line = document.createElement('div');
  line.className = 'log-line';
  line.textContent = text;
  target.appendChild(line);
  target.scrollTop = target.scrollHeight;
}

window.onLog = appendLog;

window.onProgress = function (page, percent, detail) {
  const prefix = page === 'bili' ? 'bili' : 'xhs';
  const fill = $(prefix + '-fill');
  const label = $(prefix + '-progress').querySelector('.dl-progress-percent');
  const info = $(prefix + '-detail');
  if (!fill || !label || !info) return;
  if (percent < 0) {
    fill.style.width = '';
    fill.classList.add('auto');
    label.textContent = '解析中';
  } else {
    fill.classList.remove('auto');
    fill.style.width = Math.min(100, Math.max(0, percent)) + '%';
    label.textContent = percent >= 100 ? '完成' : Math.round(percent) + '%';
  }
  info.textContent = detail || '';
};

window.onBusy = function (value) {
  busy = value;
  const status = $('status');
  status.classList.toggle('busy', value);
  status.innerHTML = '<span class="status-dot"></span>' + (value ? '下载中' : '就绪');
  $('progress').classList.toggle('show', value);
  $('xhs-start').disabled = value;
  $('bili-start').disabled = value;
};

function selectedIndices() {
  return Array.from($('preview-grid').querySelectorAll('.preview-check:checked')).map(el => Number(el.value));
}

function updatePreviewCount() {
  $('preview-count').textContent = '已选 ' + selectedIndices().length + ' 张';
}

function renderPreview(data) {
  const grid = $('preview-grid');
  grid.innerHTML = '';
  data.images.forEach(image => {
    const item = document.createElement('label');
    item.className = 'preview-item selected';
    const check = document.createElement('input');
    check.type = 'checkbox';
    check.className = 'preview-check';
    check.value = image.index;
    check.checked = true;
    check.addEventListener('change', () => {
      item.classList.toggle('selected', check.checked);
      updatePreviewCount();
    });
    const number = document.createElement('span');
    number.className = 'preview-no';
    number.textContent = String(image.index).padStart(2, '0');
    const picture = document.createElement('img');
    picture.src = image.thumb;
    picture.alt = '第 ' + image.index + ' 张';
    picture.loading = 'lazy';
    picture.referrerPolicy = 'no-referrer';
    picture.onerror = () => {
      const fallback = document.createElement('div');
      fallback.className = 'preview-fallback';
      fallback.textContent = '预览加载失败';
      picture.replaceWith(fallback);
    };
    item.append(picture, number, check);
    grid.appendChild(item);
  });
  $('preview-title').textContent = data.title;
  $('preview-sub').textContent = '共 ' + data.count + ' 张，勾选需要下载的图片';
  updatePreviewCount();
}

function closePreview() {
  $('preview-modal').classList.remove('show');
}

async function openPreview() {
  const lines = $('xhs-urls').value.split('\n').map(line => line.trim()).filter(Boolean);
  if (!lines.length) {
    appendLog('请先粘贴笔记链接');
    return;
  }
  const button = $('xhs-preview');
  button.disabled = true;
  button.textContent = '解析中…';
  try {
    const result = await api().preview_xhs(lines[0]);
    if (result.error) {
      appendLog('预览失败：' + result.error);
      return;
    }
    previewData = result;
    renderPreview(result);
    $('preview-modal').classList.add('show');
  } catch (error) {
    appendLog('预览失败：' + error);
  } finally {
    button.disabled = false;
    button.textContent = '预览选图';
  }
}

function downloadSelected() {
  const indices = selectedIndices();
  if (!indices.length) {
    appendLog('请至少勾选一张图片');
    return;
  }
  $('xhs-range').value = indices.join(',');
  closePreview();
  startXhs();
}

async function startXhs() {
  const result = await api().start_xhs(
    $('xhs-urls').value, $('xhs-dir').value, $('xhs-attempts').value,
    $('xhs-images').checked, $('xhs-range').value
  );
  if (result !== 'ok') { appendLog(result); window.onBusy(false); }
}

function ripple(button, event) {
  const rect = button.getBoundingClientRect();
  const span = document.createElement('span');
  span.style.cssText = 'position:absolute;border-radius:50%;background:rgba(255,255,255,.45);width:12px;height:12px;pointer-events:none;transform:translate(-50%,-50%);animation:ripple .55s ease-out forwards;';
  span.style.left = (event.clientX - rect.left) + 'px';
  span.style.top = (event.clientY - rect.top) + 'px';
  button.style.position = 'relative';
  button.style.overflow = 'hidden';
  button.appendChild(span);
  setTimeout(() => span.remove(), 600);
}
const style = document.createElement('style');
style.textContent = '@keyframes ripple{to{width:220px;height:220px;opacity:0}}';
document.head.appendChild(style);

document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('.nav-item').forEach(button => {
    button.addEventListener('click', () => switchPage(button.dataset.page));
  });
  document.querySelectorAll('.btn').forEach(button => {
    button.addEventListener('click', event => ripple(button, event));
  });
  document.querySelectorAll('.pick').forEach(button => {
    button.addEventListener('click', async () => {
      const input = $(button.dataset.target);
      const chosen = await api().choose_dir(input.value);
      if (chosen) input.value = chosen;
    });
  });
  $('xhs-start').addEventListener('click', startXhs);
  $('xhs-preview').addEventListener('click', openPreview);
  $('preview-close').addEventListener('click', closePreview);
  $('preview-cancel').addEventListener('click', closePreview);
  $('preview-all').addEventListener('click', () => {
    $('preview-grid').querySelectorAll('.preview-check').forEach(check => {
      check.checked = true;
      check.closest('.preview-item').classList.add('selected');
    });
    updatePreviewCount();
  });
  $('preview-none').addEventListener('click', () => {
    $('preview-grid').querySelectorAll('.preview-check').forEach(check => {
      check.checked = false;
      check.closest('.preview-item').classList.remove('selected');
    });
    updatePreviewCount();
  });
  $('preview-download').addEventListener('click', downloadSelected);
  $('preview-modal').addEventListener('click', event => {
    if (event.target === $('preview-modal')) closePreview();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') closePreview();
  });
  $('bili-start').addEventListener('click', async () => {
    const quality = Number($('bili-quality').value);
    const result = await api().start_bili($('bili-urls').value, $('bili-dir').value, quality);
    if (result !== 'ok') { appendLog(result); window.onBusy(false); }
  });
  $('bili-cookie-save').addEventListener('click', async () => {
    const result = await api().save_bili_cookie($('bili-cookie-input').value);
    $('bili-cookie-msg').textContent = result === 'ok' ? '已保存' : result;
    if (result === 'ok') refreshBiliCookie();
  });
  $('cookie-save').addEventListener('click', async () => {
    const result = await api().save_cookie($('cookie-input').value);
    $('cookie-msg').textContent = result === 'ok' ? '已保存' : result;
    if (result === 'ok') refreshCookie();
  });
  $('open-logs').addEventListener('click', () => api().open_logs());
});

function refreshCookie() {
  api().cookie_status().then(status => {
    const label = $('cookie-status');
    label.textContent = status === '已配置' ? '状态：已配置' : '状态：未配置，请粘贴浏览器 Cookie';
    label.classList.toggle('unset', status !== '已配置');
  });
}

function refreshBiliCookie() {
  api().bili_cookie_status().then(status => {
    const label = $('bili-cookie-status');
    label.textContent = status === '已配置' ? '状态：已配置' : '状态：未配置（4K/60帧需要大会员）';
    label.classList.toggle('unset', status !== '已配置');
  });
}

window.addEventListener('pywebviewready', function () {
  api().default_dir().then(dir => {
    $('xhs-dir').value = dir;
    $('bili-dir').value = dir;
  });
  refreshCookie();
  refreshBiliCookie();
  switchPage('xhs');
});
