/* 界面调试工具条 —— 仅 design/ 目录使用
 * 用法：打开 launcher-mock-6.html，右下角圆形按钮或按 F2。
 * 调好的数值点「导出 CSS」复制，粘给我就能落进正式样式。
 */
(function () {
  'use strict';

  var DEFAULTS = {
    r: '9px',           // 卡片圆角
    accent: '#ffd400',  // 主色
    rowPad: '8px',      // 开关行上下内边距
    fs: '13px'          // 正文字号
  };
  var KEY = 'csk-dev-vars';

  var state = Object.assign({}, DEFAULTS, load());

  function load() {
    try { return JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) { return {}; }
  }
  function save() {
    try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {}
  }

  function apply() {
    var s = document.documentElement.style;
    s.setProperty('--r', state.r);
    s.setProperty('--y', state.accent);
    s.setProperty('--y2', shade(state.accent, -0.08));
    s.setProperty('--row-pad', state.rowPad);
    s.setProperty('--fs', state.fs);
  }

  // 主色按亮度微调出 --y2（按钮描边）
  function shade(hex, amt) {
    var m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
    if (!m) return hex;
    var n = parseInt(m[1], 16);
    var r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
    function f(v) {
      v = Math.round(v + 255 * amt);
      return Math.max(0, Math.min(255, v));
    }
    return '#' + ((1 << 24) + (f(r) << 16) + (f(g) << 8) + f(b)).toString(16).slice(1);
  }

  // ---------- DOM ----------
  var bar = document.createElement('div');
  bar.className = 'devbar';
  bar.innerHTML = [
    '<div class="dev-fab" title="界面调试 (F2)">⚙</div>',
    '<div class="dev-panel">',
    '  <h4>页面</h4>',
    '  <div class="dev-tabs">',
    '    <button class="dev-btn on" data-page="0">仪表盘</button>',
    '    <button class="dev-btn" data-page="1">准备</button>',
    '    <button class="dev-btn" data-page="2">直播</button>',
    '    <button class="dev-btn" data-page="3">小人</button>',
    '    <button class="dev-btn" data-page="4">档案</button>',
    '  </div>',
    '  <div class="sec">',
    '    <h4>视图</h4>',
    '    <div class="dev-row"><span class="lbl">窗口</span>',
    '      <button class="dev-btn" data-size="1280x800">1280</button>',
    '      <button class="dev-btn" data-size="1440x900">1440</button>',
    '      <button class="dev-btn" data-size="1200x760">1200</button></div>',
    '    <div class="dev-row"><span class="lbl">适应</span>',
    '      <button class="dev-btn on" data-fit="1">缩放到可见</button>',
    '      <button class="dev-btn" data-fit="0">原始大小</button></div>',
    '  </div>',
    '  <div class="sec">',
    '    <h4>叠加</h4>',
    '    <div class="dev-row"><span class="lbl">辅助</span>',
    '      <button class="dev-btn" data-ov="grid">网格</button>',
    '      <button class="dev-btn" data-ov="outline">描边</button>',
    '      <button class="dev-btn" data-ov="hover">悬停标签</button></div>',
    '  </div>',
    '  <div class="sec">',
    '    <h4>变量（拖完点导出）</h4>',
    '    <div class="dev-row"><span class="lbl">圆角</span>',
    '      <input type="range" id="d-r" min="0" max="18" step="1"><span class="val" id="v-r"></span></div>',
    '    <div class="dev-row"><span class="lbl">主色</span>',
    '      <input type="color" id="d-accent"><span class="val" id="v-accent" style="flex:1;text-align:left"></span></div>',
    '    <div class="dev-row"><span class="lbl">行距</span>',
    '      <input type="range" id="d-rowPad" min="2" max="16" step="1"><span class="val" id="v-rowPad"></span></div>',
    '    <div class="dev-row"><span class="lbl">字号</span>',
    '      <input type="range" id="d-fs" min="11" max="16" step="0.5"><span class="val" id="v-fs"></span></div>',
    '  </div>',
    '  <div class="sec">',
    '    <div class="dev-row" style="gap:6px">',
    '      <button class="dev-btn pri" id="d-export">导出 CSS</button>',
    '      <button class="dev-btn" id="d-reset">重置</button>',
    '      <button class="dev-btn" id="d-copy">复制链接</button>',
    '    </div>',
    '    <div class="dev-note" id="d-note">F2 开关面板 · 数字键 1–5 切页 · G 网格 · O 描边 · H 悬停</div>',
    '  </div>',
    '</div>'
  ].join('\n');
  document.body.appendChild(bar);

  var gridEl = document.createElement('div'); gridEl.className = 'dev-grid';
  var tipEl = document.createElement('div'); tipEl.className = 'dev-tip';
  var rulerEl = document.createElement('div'); rulerEl.className = 'dev-ruler';
  document.body.appendChild(gridEl);
  document.body.appendChild(tipEl);
  document.body.appendChild(rulerEl);

  var panel = bar.querySelector('.dev-panel');
  var fab = bar.querySelector('.dev-fab');
  function togglePanel(force) {
    var on = (force === undefined) ? !panel.classList.contains('on') : force;
    panel.classList.toggle('on', on);
    document.body.classList.toggle('dev-open', on);
    layoutScale();
  }
  fab.onclick = function () { togglePanel(); };

  // ---------- 页面切换 ----------
  function gotoPage(i) {
    if (typeof window.gotoPage === 'function') { window.gotoPage(i); return; }
    var items = document.querySelectorAll('.rail-item');
    items.forEach(function (x) { x.classList.toggle('on', +x.dataset.p === i); });
    document.querySelectorAll('#pages > section').forEach(function (s, j) {
      s.classList.toggle('on', j === i);
    });
  }
  bar.querySelectorAll('[data-page]').forEach(function (b) {
    b.onclick = function () {
      bar.querySelectorAll('[data-page]').forEach(function (x) { x.classList.remove('on'); });
      b.classList.add('on');
      gotoPage(+b.dataset.page);
      location.hash = '#' + b.dataset.page;
    };
  });

  // ---------- 视口 ----------
  var fit = true;
  function setWinSize(w, h) {
    var win = document.querySelector('.win');
    if (!win) return;
    win.style.width = w + 'px';
    win.style.height = h + 'px';
    layoutScale();
  }
  function layoutScale() {
    var win = document.querySelector('.win');
    if (!win) return;
    if (!fit) { win.style.transform = ''; return; }
    var pad = document.body.classList.contains('dev-open') ? 306 : 0;
    var k = Math.min((innerWidth - pad - 40) / win.offsetWidth,
                     (innerHeight - 40) / win.offsetHeight, 1);
    win.style.transform = 'scale(' + k.toFixed(3) + ')';
    win.style.transformOrigin = 'center center';
  }
  bar.querySelectorAll('[data-size]').forEach(function (b) {
    b.onclick = function () {
      bar.querySelectorAll('[data-size]').forEach(function (x) { x.classList.remove('on'); });
      b.classList.add('on');
      var p = b.dataset.size.split('x');
      setWinSize(+p[0], +p[1]);
    };
  });
  bar.querySelectorAll('[data-fit]').forEach(function (b) {
    b.onclick = function () {
      bar.querySelectorAll('[data-fit]').forEach(function (x) { x.classList.remove('on'); });
      b.classList.add('on');
      fit = b.dataset.fit === '1';
      layoutScale();
    };
  });
  addEventListener('resize', layoutScale);

  // ---------- 叠加 ----------
  function toggle(kind) {
    if (kind === 'grid') { gridEl.classList.toggle('on'); return gridEl.classList.contains('on'); }
    if (kind === 'outline') {
      document.body.classList.toggle('dev-outline');
      return document.body.classList.contains('dev-outline');
    }
    if (kind === 'hover') { tipEl.classList.toggle('on'); return tipEl.classList.contains('on'); }
  }
  bar.querySelectorAll('[data-ov]').forEach(function (b) {
    b.onclick = function () {
      var on = toggle(b.dataset.ov);
      b.classList.toggle('on', on);
    };
  });

  document.addEventListener('mousemove', function (e) {
    if (!tipEl.classList.contains('on')) return;
    var el = e.target;
    if (!el || el === document.body) { tipEl.textContent = ''; return; }
    var r = el.getBoundingClientRect();
    var cls = (el.className || '').toString().split(' ')[0];
    tipEl.textContent = (el.tagName.toLowerCase() + (cls ? '.' + cls : '')) +
      '  ' + Math.round(r.width) + '×' + Math.round(r.height) +
      '  @' + Math.round(r.left) + ',' + Math.round(r.top);
    tipEl.style.left = (e.clientX + 14) + 'px';
    tipEl.style.top = (e.clientY + 14) + 'px';
  });

  // ---------- 变量 ----------
  function bindRange(id, key, parse, fmt) {
    var el = document.getElementById(id);
    var val = document.getElementById('v-' + key);
    el.value = parse(state[key]);
    val.textContent = fmt(state[key]);
    el.oninput = function () {
      state[key] = fmt(el.value);
      val.textContent = state[key];
      apply(); save();
    };
  }
  var colorEl = document.getElementById('d-accent');
  var colorVal = document.getElementById('v-accent');
  colorEl.value = state.accent;
  colorVal.textContent = state.accent;
  colorEl.oninput = function () {
    state.accent = colorEl.value;
    colorVal.textContent = state.accent;
    apply(); save();
  };

  function px(v) { return parseFloat(v) + 'px'; }
  bindRange('d-r', 'r', parseFloat, px);
  bindRange('d-rowPad', 'rowPad', parseFloat, px);
  bindRange('d-fs', 'fs', parseFloat, px);

  document.getElementById('d-reset').onclick = function () {
    state = Object.assign({}, DEFAULTS);
    localStorage.removeItem(KEY);
    location.reload();
  };

  document.getElementById('d-export').onclick = function () {
    var css = ':root{\n' +
      '  --r: ' + state.r + ';\n' +
      '  --y: ' + state.accent + ';\n' +
      '  --y2: ' + shade(state.accent, -0.08) + ';\n' +
      '  --row-pad: ' + state.rowPad + ';\n' +
      '  --fs: ' + state.fs + ';\n' +
      '}';
    copy(css);
    note('已复制到剪贴板，粘给我即可');
  };

  document.getElementById('d-copy').onclick = function () {
    copy(location.href);
    note('链接已复制');
  };

  function copy(text) {
    if (navigator.clipboard) { navigator.clipboard.writeText(text).catch(fallback); }
    else fallback();
    function fallback() {
      var ta = document.createElement('textarea');
      ta.value = text; document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); } catch (e) {}
      document.body.removeChild(ta);
    }
  }
  function note(msg) {
    var n = document.getElementById('d-note');
    var old = n.textContent;
    n.textContent = msg;
    setTimeout(function () { n.textContent = old; }, 1800);
  }

  // ---------- 快捷键 ----------
  addEventListener('keydown', function (e) {
    if (/input|select|textarea/i.test(e.target.tagName)) return;
    if (e.key === 'F2') { e.preventDefault(); togglePanel(); return; }
    if (e.key >= '1' && e.key <= '5') {
      var i = +e.key - 1;
      var b = bar.querySelector('[data-page="' + i + '"]');
      if (b) b.click();
      return;
    }
    if (e.key === 'g' || e.key === 'G') { bar.querySelector('[data-ov="grid"]').click(); }
    if (e.key === 'o' || e.key === 'O') { bar.querySelector('[data-ov="outline"]').click(); }
    if (e.key === 'h' || e.key === 'H') { bar.querySelector('[data-ov="hover"]').click(); }
  });

  // ---------- 启动 ----------
  apply();
  layoutScale();
  var m = (location.hash || '').match(/(\d+)/);
  if (m) {
    var b = bar.querySelector('[data-page="' + m[1] + '"]');
    if (b) b.click();
  }
  if (location.search.indexOf('nofit') >= 0) { fit = false; layoutScale(); }
  if (location.search.indexOf('bar') >= 0) togglePanel(true);
})();
