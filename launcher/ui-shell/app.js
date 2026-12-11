/* 启动器窗口桥 —— 由 Server.ShellTransform 注入到 launcher.html 末尾。
   1. 标题栏拖动 / 最小化 / 最大化 / 关闭 走 WebView2 postMessage
   2. 仪表盘 ▶ 接真 /api/launch，状态用 /api/status 轮询
   3. 插件在线时，皮肤/计分板预览直接指向 127.0.0.1:8770 的真页面 */
(function () {
  'use strict';

  var hasWebView = !!(window.chrome && window.chrome.webview);
  document.documentElement.classList.add('app');

  function post(obj) {
    try { window.chrome.webview.postMessage(JSON.stringify(obj)); } catch (e) {}
  }
  if (!hasWebView) return;

  var PLUGIN = 'http://127.0.0.1:8770';
  var MAXIMIZED = false;
  // 总闸永远可点：关掉插件后设计稿会把 #featCard 整体锁定，
  // 连总闸一起拦就再也开不回来（死锁）
  var ALWAYS_CLICKABLE = { masterSw: 1 };

  /// 测试模式说明条：贴在标题栏下面，页面滚动也不会跑
  function showFreshBanner() {
    if (document.getElementById('cskFresh')) return;
    var bar = document.createElement('div');
    bar.id = 'cskFresh';
    bar.className = 'csk-fresh';
    bar.innerHTML = '<b>测试模式</b>：不读也不写真实配置（状态目录是临时的），所以' +
      '<b>没有绑定游戏目录</b> —— 插件配置、叠层预览、计分板数据都不会加载，这是预期行为。' +
      '<span>要测这些请用正常模式打开启动器。</span>' +
      '<button class="csk-fresh-x" title="知道了">×</button>';
    var host = document.querySelector('.titlebar');
    if (host && host.parentNode) host.parentNode.insertBefore(bar, host.nextSibling);
    else document.body.appendChild(bar);
    bar.querySelector('.csk-fresh-x').addEventListener('click', function () {
      if (bar.parentNode) bar.parentNode.removeChild(bar);
    });
  }

  /* ---------------- 窗口按钮 ---------------- */
  (function () {
    var bar = document.querySelector('.titlebar');
    if (!bar) return;
    var btns = bar.querySelectorAll('.tb-btn');
    var btnMin = btns[0], btnMax = btns[1], btnClose = btns[2];

    if (btnMin) btnMin.onclick = function (e) { e.stopPropagation(); post({ cmd: 'min' }); };
    if (btnMax) btnMax.onclick = function (e) { e.stopPropagation(); post({ cmd: 'max' }); };
    if (btnClose) btnClose.onclick = function (e) { e.stopPropagation(); post({ cmd: 'close' }); };

    // 标题栏空白处按住 = 拖窗。指示灯/面板这类交互控件必须排除，
    // 否则 mousedown 先被换成 HTCAPTION 拖动，click 根本到不了元素（点不开就是这个原因）。
    bar.addEventListener('mousedown', function (e) {
      if (e.button !== 0) return;
      if (e.target.closest('.tb-btn, .tb-ready')) return;
      post({ cmd: 'drag' });
    });
    bar.addEventListener('dblclick', function (e) {
      if (e.target.closest('.tb-btn, .tb-ready')) return;
      post({ cmd: 'max' });
    });

    // 原生这侧改窗口状态时同步按钮观感
    window.chrome.webview.addEventListener('message', function (ev) {
      var d = ev.data;
      if (!d || d.cmd !== 'state') return;
      MAXIMIZED = !!d.max;
      if (btnMax) btnMax.classList.toggle('ismax', MAXIMIZED);
    });
  })();

  /* ---------------- 小工具 ---------------- */
  function getJson(url) {
    return fetch(url, { cache: 'no-store' }).then(function (r) { return r.json(); });
  }
  function postJson(url, body) {
    return fetch(url, {
      method: 'POST', cache: 'no-store',
      headers: { 'X-CSK-Token': window.__CSK_TOKEN || '', 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    }).then(function (r) { return r.json(); });
  }
  window.cskPost = postJson;

  function fmtDur(sec) {
    if (sec < 60) return sec + 's';
    var m = Math.floor(sec / 60), s = sec % 60;
    return m + 'm ' + (s < 10 ? '0' : '') + s + 's';
  }

  /* ---------------- 仪表盘：启动卡 ---------------- */
  var launchState = { running: false, startedAt: 0, card: null, btn: null, dur: null, text: null, cfg: null,
                      memMb: 0, amdaemon: null, stale: false };

  function paintCard() {
    var s = launchState;
    if (!s.card) return;
    s.card.classList.toggle('running', s.running);
    // 进程在、但健康检查不过（amdaemon 没起 / 内存只有几十 MB）= 上次启动残留：
    // 这种状态下按钮永远「不响应」，必须先把人喊醒，别让他以为是界面坏了
    s.card.classList.toggle('stale', !!(s.running && s.stale));
    if (s.dur) s.dur.textContent = s.running ? fmtDur(Math.floor((Date.now() - s.startedAt) / 1000)) : '—';
    if (s.cfg) s.cfg.classList.toggle('warn', s.running || s.starting);
    if (s.text) {
      if (s.running) s.text.textContent = '运行中 · 改动需先退出游戏再应用';
      else if (s.starting) {
        var sec = Math.floor((Date.now() - (s.startAt || Date.now())) / 1000);
        s.text.textContent = '正在启动 start.bat… ' + sec + 's（amdaemon + 注入 + 切分辨率）';
      } else s.text.textContent = '配置已应用';
    }
  }

  function wireLaunch() {
    var card = document.querySelector('.hc-status');
    if (!card) return;
    launchState.card = card;
    launchState.btn = card.querySelector('.go');
    var vs = card.querySelectorAll('.foot .v');
    launchState.dur = vs[2] || null;
    launchState.cfg = document.getElementById('cfgLine');
    launchState.text = document.getElementById('cfgText');

    if (launchState.btn) {
      launchState.btn.onclick = function () {
        if (launchState.running) {
          // 游戏已经在跑：不替用户杀进程，但必须说清为什么点不动。
          // （这里以前是静默 return，注释写着"只提示"，实际一行提示都没有）
          var s = launchState;
          var up = s.startedAt ? fmtDur(Math.floor((Date.now() - s.startedAt) / 1000)) : '刚才';
          if (s.stale) {
            toastMessage('上次启动残留：chusanApp 还在，但只有 ' + s.memMb + ' MB、amdaemon 没起。' +
                         '先结束它（任务管理器搜 chusanApp）再点这里');
          } else {
            toastMessage('游戏已在运行（' + up + '），不会重复拉 start.bat');
          }
          return;
        }
        launchState.btn.disabled = true;
        launchState.starting = true;
        paintCard();
        postJson('/api/launch', {}).then(function (d) {
          launchState.btn.disabled = false;
          if (!d || !d.ok) {
            launchState.starting = false;
            paintCard();
            toastMessage((d && d.error) || '启动失败');
            return;
          }
          toastMessage('已运行 ' + (d.note || 'start.bat') + '，amdaemon 起好后会自己出画面');
          launchState.starting = true;
          launchState.startAt = Date.now();
          setTimeout(poll, 1500);
        }).catch(function () {
          launchState.btn.disabled = false;
          launchState.starting = false;
          paintCard();
          toastMessage('启动器没响应');
        });
      };
    }
  }

  /* S4：整页不再弹 alert。设计稿内联脚本里的 alert(...) 一律转成底部 toast；
     需要"进卡内"的失败用 cskFail(msg)，它优先写到当前卡的 stMsg，没有就退回 toast。 */
  window.alert = function (msg) { try { toastMessage(String(msg == null ? '' : msg)); } catch (e) {} };
  window.cskFail = function (msg) {
    var box = document.querySelector('#pg-settings .stMsg, #pg-settings .msg, .cardStatus');
    if (box) { box.textContent = String(msg || ''); box.classList.add('bad'); }
    try { toastMessage(String(msg || '')); } catch (e) {}
  };

  /* 在普通浏览器里（没有 WebView2 宿主）也要能跑：post 缺失时给个空实现，
     否则第一处 post(...) 就会抛，后面所有逻辑（深链、弹窗）全不执行。 */
  if (typeof window.post !== 'function') {
    window.post = function (msg) { try { console.log('[csk post]', msg); } catch (e) {} };
  }

  function toastMessage(msg, kind) {
    var el = document.getElementById('appToast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'appToast';
      el.style.cssText = 'position:fixed;left:50%;top:42px;transform:translateX(-50%);' +
        'background:#16161a;color:#fff;padding:9px 16px;border-radius:8px;font-size:13px;' +
        'box-shadow:0 10px 30px -12px #0008;z-index:99;opacity:0;transition:opacity .18s;' +
        'pointer-events:none;max-width:min(620px,86vw);text-align:center;white-space:normal';
      document.body.appendChild(el);
    }
    // 和卡片同一套颜色语义：红=失败，琥珀=警告，黑=普通回执
    el.style.background = kind === 'bad' ? '#8f1f1f' : (kind === 'warn' ? '#8a6a10' : '#16161a');
    el.textContent = msg;
    el.style.opacity = '1';
    clearTimeout(el._t);
    el._t = setTimeout(function () { el.style.opacity = '0'; }, 2600);
  }
  window.cskToast = toastMessage;

  /* ---------------- 状态轮询 ---------------- */
  var lastPluginUp = null;

  /* ---------------- 真实运行数据：上次运行 / 内存（没有就显示 —，不摆假数字） ---------------- */
  function pad2(n) { return (n < 10 ? '0' : '') + n; }

  function hmOf(ms) { var d = new Date(ms); return pad2(d.getHours()) + ':' + pad2(d.getMinutes()); }

  function dayOf(ms) {
    var d = new Date(ms), now = new Date();
    var same = function (a, b) { return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate(); };
    if (same(d, now)) return '今天';
    var y = new Date(now.getTime() - 86400000);
    if (same(d, y)) return '昨天';
    return (d.getMonth() + 1) + '月' + d.getDate() + '日';
  }

  function fmtDurShort(sec) {
    sec = Math.max(0, Math.floor(sec));
    var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60);
    if (h) return h + 'h' + (m ? m + 'm' : '');
    if (m) return m + 'm';
    return sec + 's';
  }

  function paintRuntime(d) {
    var run = (d && d.run) || {};
    var card = document.getElementById('cardLastRun');
    if (card) {
      var big = card.querySelector('.big'), sub = card.querySelector('.sub');
      if (run.start) {
        if (big) {
          // 同一分钟内开始和结束会显示成「02:59 — 02:59」，只留一个
          var t0 = hmOf(run.start), t1 = run.end ? hmOf(run.end) : '';
          big.textContent = !t1 || t1 === t0 ? t0 : t0 + ' — ' + t1;
        }
        var durSec = ((run.end || Date.now()) - run.start) / 1000;
        var line = '时长 ' + fmtDurShort(durSec);
        // ready_ms 是启动器自己那一侧的计时，几十毫秒就"就绪"了，显示出来只有噪声（实测 9ms → "0.0 s"）。
        // 只有真的等了半秒以上才写出来。
        if (run.ready_ms && run.ready_ms >= 500) line += ' · 到就绪 ' + (run.ready_ms / 1000).toFixed(1) + ' s';
        if (sub) sub.textContent = line;
      } else {
        if (big) big.textContent = '暂无记录';
        if (sub) sub.textContent = '启动一次游戏后这里会有数据';
      }
    }

    var memCard = document.getElementById('cardMem');
    if (memCard) {
      var mb = (d && d.mem_mb) | 0, peak = (d && d.mem_peak_mb) | 0;
      var bigM = memCard.querySelector('.big');
      if (bigM) bigM.innerHTML = (mb ? mb : '—') + ' <small>MB</small>';
      var bar = memCard.querySelector('.bar i');
      if (bar) bar.style.width = (mb && peak ? Math.min(100, Math.round(mb * 100 / peak)) : 0) + '%';
    }

    // 配置已应用 / 曲库上次扫描：用文件 mtime，不写死
    var cfgText = document.getElementById('cfgText');
    if (cfgText) {
      if (d && d.ini_mtime) cfgText.textContent = '配置已应用 · ' + hmOf(d.ini_mtime);
      else if (!(d && d.game_bin_ok)) cfgText.textContent = '还没装插件 · 先选游戏目录';
      else cfgText.textContent = '还没装插件';
    }
    // 版本对账：启动器 / 插件（运行中）/ 发布包里的插件；对不上出红条，点一下直接更新
    var vL = document.getElementById('verLauncher');
    if (vL) {
      vL.textContent = d.launcher_version || d.version || '—';
      var vP = document.getElementById('verPlugin');
      var vE = document.getElementById('verExpected');
      if (vP) vP.textContent = d.plugin_version || (d.plugin_up ? '—' : '未运行');
      if (vE) vE.textContent = d.plugin_expected || '未随包';
      var bad = document.getElementById('verBad');
      if (bad) {
        bad.hidden = !d.version_mismatch;
        if (d.version_mismatch && !bad.dataset.csk) {
          bad.dataset.csk = '1';
          bad.onclick = function () {
            bad.textContent = '正在更新…';
            postJson('/api/plugin/install', { force: true }).then(function (r) {
              bad.textContent = r && r.ok ? '已更新 · 重开游戏后生效' : ('更新失败：' + ((r && r.error) || '未知'));
              loadPluginConfig(); refreshDoctor();
              setTimeout(function () { bad.hidden = true; }, 4000);
            }).catch(function () { bad.textContent = '更新失败 · 看日志'; });
          };
        }
      }
    }

    // 轮播第二张（data-k="lib"）才是曲库卡；第一张是 paintDoctor 写的插件现状，别互相覆盖。
    // 时间必须取 music_db.tsv 的 mtime —— best.json 是成绩数据（可能是几个月前），
    // 以前拿它当"曲库上次扫描"，卡片上就显示成一个旧的日期。
    LAST_STATUS = d || null;
    var adDesc = document.querySelector('#adBar .ad-slide[data-k="lib"] .ad-d');
    if (adDesc && d) {
      adDesc.textContent = d.music_db_mtime
        ? ('曲库更新 ' + dayOf(d.music_db_mtime) + ' ' + hmOf(d.music_db_mtime) +
           '；重拉走「游戏设置 → 安装 · 更新插件」。')
        : '还没拉过曲库；「游戏设置 → 安装 · 更新插件」里可以重建。';
    }

    // 卡片底部那三列（上次启动 / 插件版本 / 运行时长）已经删了，这里不再写
  }

  /* ---------------- 计分板「叠层预览」：按页面真实尺寸做 contain 适配 ----------------
     设计稿写的是 560×1080（OBS 画布），但页面实际是 570×960，照 1080 缩放会留下一大块空白。
     同源能读到真实尺寸；跨源（8770）时退回 OBS 的 1920×1080。 */
  function fitBoardFrame() {
    var box = document.getElementById('pvw');
    if (!box) return;
    var f = box.querySelector('iframe');
    if (!f) return;
    var W = 1920, H = 1080;
    try {
      var d = f.contentDocument;
      if (d && d.documentElement) {
        var w0 = d.documentElement.scrollWidth, h0 = d.documentElement.scrollHeight;
        if (w0 > 100 && h0 > 100) { W = w0; H = h0; }
      }
    } catch (e) { /* 跨源：保持 OBS 尺寸 */ }

    var b = box.getBoundingClientRect();
    if (b.width < 40 || b.height < 40) return;

    // 叠层页面把 #stack 贴在画布底部（OBS 视角），预览里上半就是空的。
    // 只在预览这个 iframe 里把 #stack 改成普通流，再按真实内容尺寸 contain 缩放。
    try {
      var d2 = f.contentDocument;
      if (d2 && d2.head && !d2.getElementById('csk-preview-css')) {
        var st2 = d2.createElement('style');
        st2.id = 'csk-preview-css';
        st2.textContent = '#stack{position:static !important;margin:0 !important}' +
                          'html,body{background:transparent !important;overflow:hidden !important}';
        d2.head.appendChild(st2);
      }
      if (d2 && d2.documentElement && d2.getElementById('csk-preview-css')) {
        var w1 = d2.documentElement.scrollWidth, h1 = d2.documentElement.scrollHeight;
        if (w1 > 100 && h1 > 100) { W = w1; H = h1; }
      }
    } catch (e) {}

    var k = Math.min(b.width / W, b.height / H);
    var left = Math.max(0, (b.width - W * k) / 2);
    var top = Math.max(0, (b.height - H * k) / 2);
    f.style.width = W + 'px';
    f.style.height = H + 'px';
    f.style.transform = 'scale(' + k + ')';
    f.style.left = left + 'px';
    f.style.top = top + 'px';
  }

  function fitBoardPreview() {
    var bw = document.querySelector('#pvw');
    var bf = bw && bw.querySelector('iframe');
    if (!bw || !bf) return;
    var w0 = 570, h0 = 700;
    try {
      var d = bf.contentDocument;
      var st = d && d.getElementById('stack');
      if (st && st.offsetHeight > 100) {
        w0 = st.offsetWidth || w0;
        h0 = st.offsetHeight;
      } else if (d && d.documentElement) {
        var w1 = d.documentElement.scrollWidth, h1 = d.documentElement.scrollHeight;
        if (w1 > 100 && h1 > 100) { w0 = w1; h0 = h1; }
      }
    } catch (e) {}
    h0 = Math.min(h0, 1400);
    var availW = bw.clientWidth || 400, availH = bw.clientHeight || 600;
    if (availW < 40) return;
    // 只按宽度适配：页面高度量出来会飘（body 100vh / 队列布局），按高算会被压成一小坨
    var s = availW / w0;
    if (h0 * s > availH * 1.6) s = availH / h0;   // 极端过高时再退回按高
    bf.style.position = 'relative';
    bf.style.left = '0';
    bf.style.top = '0';
    bf.style.width = w0 + 'px';
    bf.style.height = h0 + 'px';
    bf.style.zoom = '1';
    bf.style.transform = 'scale(' + s + ')';
    bf.style.transformOrigin = '0 0';
    try { bf.contentWindow.scrollTo(0, 0); } catch (e) {}
  }

  /* 布局就绪后跑一次：立即 → 下一帧 → 120ms 兜底。
     以前到处是 400/450/700/1800 的魔法延时，同类"第一次打开不对"反复从这里冒出来。 */
  function afterLayout(fn) {
    if (typeof fn !== 'function') return;
    try { fn(); } catch (e) {}
    if (window.requestAnimationFrame) requestAnimationFrame(function () { try { fn(); } catch (e) {} });
    setTimeout(function () { try { fn(); } catch (e) {} }, 120);
  }

  /// 每个 init 单独兜异常。以前是平铺调用：一个抛错，后面所有初始化都不执行，
  /// 表现成"某块界面不更新"而且日志里什么都没有（今天那个 var 提升 bug 就是这么藏住的）。
  function safeInit(name, fn) {
    try { if (typeof fn === 'function') fn(); }
    catch (e) {
      try { Log2('init ' + name + ' failed: ' + (e && e.message)); } catch (e2) {}
      try { post({ cmd: 'log', msg: 'INIT FAIL ' + name + ': ' + (e && e.message) }); } catch (e3) {}
    }
  }

  /// 离开某页就把它的预览挂起（about:blank），回来再装回去。
  /// 计分板 / 直播页的预览切走后仍在跑 logoIdle、跑马灯，白烧 CPU。
  function wirePreviewSuspend() {
    if (typeof window.gotoPage !== 'function' || window.gotoPage.__cskSuspend) return;
    var orig = window.gotoPage;
    var map = [
      { page: 3, sel: '#pvframe' },
      { page: 4, sel: '#pvwChat iframe' },
      { page: 4, sel: '#pg-live .qprev iframe' },
      { page: 5, sel: '#pvwMascot iframe' }
    ];
    var wrapped = function (i) {
      orig.apply(this, arguments);
      var page = +i;
      map.forEach(function (m) {
        var el = document.querySelector(m.sel);
        if (!el) return;
        if (page === m.page) {
          var want = el.dataset.cskSuspended;
          if (want) {
            el.dataset.cskSuspended = '';
            el.setAttribute('src', want);
          }
          // 小人页：框在隐藏时量不到宽度，回到这页要重新按框宽铺一次
          if (m.sel.indexOf('pvwMascot') >= 0 && window.__cskMascotSync) {
            setTimeout(function () { window.__cskMascotSync(); }, 0);
          }
        } else {
          var cur = el.getAttribute('src');
          if (cur && cur !== 'about:blank') {
            el.dataset.cskSuspended = cur;
            el.setAttribute('src', 'about:blank');
          }
        }
      });
    };
    wrapped.__cskSuspend = 1;
    window.gotoPage = wrapped;
  }

  var lastQueueEnabled = null;

  function fixQueueFrame() {
    var q = document.querySelector('#pg-live .qprev iframe');
    try { if (q && q.contentWindow) q.contentWindow.location.reload(); } catch (e) {}
  }

  function poll() {
    getJson('/api/status').then(function (d) {
      if (!d) return;
      var running = !!d.game_running;
      launchState.memMb = d.mem_mb || 0;
      launchState.amdaemon = !!d.amdaemon_running;
      // 健康检查：真游戏吃 1~2 GB 且必然带 amdaemon；几十 MB / 没有 amdaemon = 出画面前就挂了
      launchState.stale = running && (!d.amdaemon_running || (d.mem_mb > 0 && d.mem_mb < 300));
      if (running !== launchState.running) {
        try { post({ cmd: 'log', msg: 'status: game_running ' + launchState.running + ' -> ' + running }); } catch (e) {}
        // 一局结束（true -> false）就把成绩表刷新一遍，省得用户以为没记上
        if (!running && typeof refreshScoreData === 'function') refreshScoreData();
        launchState.running = running;
        if (running && !launchState.startedAt) launchState.startedAt = Date.now();
        if (running) {
          launchState.starting = false;
          if (!d.amdaemon_running) {
            toastMessage('amdaemon 没起来 —— 游戏会连不上网，看 start.bat 那个黑窗口的报错');
          } else {
            toastMessage('游戏已启动');
          }
        }
        paintCard();
      }
      if (running && !d.amdaemon_running && launchState.text) {
        launchState.text.textContent = launchState.stale
          ? '上次启动残留 · ' + (d.mem_mb || 0) + ' MB · 先结束 chusanApp 再启动'
          : 'amdaemon 没起来 · 游戏连不上网';
      }
      if (launchState.starting && !running) {
        // start.bat 拉起 amdaemon/注入要十几秒，期间持续刷计时
        if (Date.now() - (launchState.startAt || 0) > 120000) {
          launchState.starting = false;
          toastMessage('两分钟还没出画面，看 start.bat 窗口里的报错');
        }
        paintCard();
      }
      // 测试模式（--fresh）：标题栏标出来，正文再挂一条说明条。
      // 这个模式不绑定游戏目录，所以插件配置、叠层预览、计分板数据都是空的 ——
      // 不解释清楚，看起来就像界面坏了。
      if (d.fresh) {
        var tbTitle = document.querySelector('.tb-title');
        if (tbTitle && tbTitle.textContent.indexOf('测试模式') < 0)
          tbTitle.textContent += ' · 测试模式（不保存）';
        showFreshBanner();
        // 这两个卡全靠游戏目录里的 segatools.ini / start.bat：测试模式没有目录，
        // 留着只会显示「读取失败」「没有改动」，直接收起来，别摆给人看。
        ['cardSegatools', 'cardDisplay'].forEach(function (id) {
          var c = document.getElementById(id);
          if (c) c.hidden = true;
        });
      }
      // 标题栏版本 = 启动器自己的版本（csproj 的 <Version>），和插件版本是两回事
      var tbVer = document.getElementById('tbVer');
      if (tbVer && d.version) tbVer.textContent = 'v' + d.version;
      if (d.launch_target && launchState.btn) {
        launchState.btn.title = '启动 ' + d.launch_note;
      }
      if (running && launchState.dur) {
        launchState.dur.textContent = fmtDur(Math.floor((Date.now() - launchState.startedAt) / 1000));
      }
      paintRuntime(d);

      // 「点歌板」/「点歌队列」两个开关联动：以 /api/status 的 queue_enabled 为准
      if (typeof d.queue_enabled === 'boolean' && d.queue_enabled !== lastQueueEnabled) {
        lastQueueEnabled = d.queue_enabled;
        // 把服务端真值写进本地模型，再统一按 ini 重画：首页那张卡是「总闸 AND 队列开关」，
        // 以前在这里直接 classList.toggle，feature.songrequest=0 时也会被点亮，跟真实状态对不上。
        mergeLocalCfg({ 'songrequest.enabled': d.queue_enabled ? '1' : '0' });
        repaintFromIni();
        if (document.querySelector('#pg-live')) fixQueueFrame();
      }

      var up = !!d.plugin_up;
      if (up !== lastPluginUp) {
        lastPluginUp = up;
        fixFrames();
        var cfg = document.getElementById('cfgLine');
        if (cfg && d.health && d.health.version) {
          var verEl = document.querySelector('.hc-status .foot .v');
          if (verEl) verEl.textContent = d.health.version;
        }
      }

      // 弹幕提示只有「直播」页看得见：别的页不再每 4 秒白拉一次 /api/state
      var liveOn = (function () {
        var s = document.getElementById('pg-live');
        return !!(s && s.classList.contains('on'));
      })();
      if (d.plugin_up) {
        if (liveOn) getJson('/api/state').then(function (st) { updateChatHint(st); }).catch(function () {});
        mountQueue('live');
        getJson('/api/chat/status').then(updatePlatformChip).catch(function () {});
      } else {
        updateChatHint({ ok: false });
        updatePlatformChip(null);
        mountQueue('demo');
      }
      fitQueueEmbed();   // 切到直播页 / 窗口尺寸变化后补一次
      ensurePannables();
      // 刷新按钮要等 pvbar 建好（ensurePannables 里才有），每次轮询都补一下
      bindPreviewFlags();
      paintDmCard();
      bindDmCard();
      bindSongLimit();
      addPreviewRefresh(document.getElementById('pvwChat'), 'chat');
      addPreviewRefresh(document.getElementById('pvwMascot'), 'mascot');
      addPreviewRefresh(document.querySelector('#pg-live .qprev'), 'queue');
      wireGameDirCard();
      bindLiveSim();

      // 本地成绩表不依赖游戏；设计稿的 render() 会在点开关时把它压灰，这里顺手还原
      if (BEST) {
        var sc = document.querySelector('.hc-score');
        if (sc && sc.classList.contains('locked')) sc.classList.remove('locked');
      }

      // 内存卡片
      if (d.health && d.health.mem) {
        var memCard = document.getElementById('cardMem');
        if (memCard) {
          var big = memCard.querySelector('.big');
          var bar = memCard.querySelector('.bar i');
          var mb = d.health.mem.working_mb || 0;
          if (big) big.innerHTML = mb + ' <small>MB</small>';
          if (bar) bar.style.width = Math.min(100, Math.round(mb / 200 * 100)) + '%';
        }
      }
    }).catch(function () {});
  }

  /* ---------------- 预览 iframe 指向真页面 ---------------- */
  // 用启动器自己服务的一页，别用 data: —— WebView2 里 data: 帧会渲染成空白
  var OFFLINE_PAGE = '/ui-shell/offline.html';
  // 离线时预览要退回的本地 demo 页（设计稿里有几处预览直接写死 8770）
  var DEMO_SRC = {
    index: '../web/index.html?demo=1',
    chat: '../web/chat.html',
    mascot: '../web/mascot.html?demo=1',
    mobile: 'mobile.html'
  };
  // 本地带不带 web/ 预览素材（dist 里带了；只拷了 exe 的裸目录没带）
  var LOCAL_DEMO_OK = null;

  function probeLocalDemo() {
    if (LOCAL_DEMO_OK !== null) return;
    fetch('../web/index.html', { method: 'HEAD', cache: 'no-store' })
      .then(function (r) { LOCAL_DEMO_OK = r.ok; })
      .catch(function () { LOCAL_DEMO_OK = false; });
  }

  function frameName(f) {
    if (f.dataset.cskName) return f.dataset.cskName;
    var hay = [f.getAttribute('src'), f.dataset.src, f.dataset.orig].join(' ');
    var names = ['index', 'chat', 'mascot', 'mobile'];
    for (var i = 0; i < names.length; i++) {
      if (hay.indexOf(names[i] + '.html') > -1) { f.dataset.cskName = names[i]; return names[i]; }
    }
    return null;
  }

  var FRAMES = { index: 1, chat: 1, mascot: 1, mobile: 1 };

  /* 预览反复重载的取证：每次给 #pvframe 写 src 都记一行到 launcher.log。
     正常情况一次启动只该出现 1~2 行；如果刷屏，就是有东西在周期性改地址。 */
  (function tracePreviewSrc() {
    var f = document.getElementById('pvframe');
    if (!f || f.__cskTraced) return;
    f.__cskTraced = true;
    var orig = f.setAttribute.bind(f);
    f.setAttribute = function (k, v) {
      if (String(k).toLowerCase() === 'src') {
        try { post({ cmd: 'log', msg: 'pvframe src -> ' + v }); } catch (e) {}
      }
      return orig(k, v);
    };
  })();

  function fixFrames() {
    // 计分板预览：设计稿把地址写死成 ?demo=1&lite=1 —— lite 会 animation:none，
    // 卡片入场/呼吸/跑马灯全停，预览就和 OBS 里播的不是一个东西了。地址只去掉 lite，别的不动。
    // 计分板预览：只在「插件上线 / 掉线」真正切换时换一次 src。
    // 以前每次 refresh 都比较字符串（浏览器读回的是绝对地址，永远对不上），
    // 结果每轮都把 iframe 重新赋一次 src → 预览整块反复重载，看起来一直在刷新。
    // 计分板预览固定用启动器自己发的 /web 页：它的 /state 已经代理了插件的
    // game/song/flow，曲绘也从启动器的 cache 出（插件那份 cache 常是空的）。
    // 以前按上下线切 8770 ↔ /web，一插一拔就整块重载，曲绘还会丢。
    var pf = document.getElementById('pvframe');
    if (pf) {
      var wantPf = boardPreviewSrc();
      if (!pf.__cskPfOnce) {
        pf.__cskPfOnce = true;
        pf.dataset.src = wantPf;
        pf.dataset.demo = boardDemo ? '1' : '0';
        pf.setAttribute('src', wantPf);
      }
    }

    var frames = document.querySelectorAll('iframe');
    if (window.__cskFrameDebug) {
      var dbg = [];
      for (var d = 0; d < frames.length; d++) dbg.push(frames[d].getAttribute('src'));
      post({ cmd: 'log', msg: 'frames: ' + JSON.stringify(dbg) + ' pluginUp=' + lastPluginUp });
    }
    for (var i = 0; i < frames.length; i++) {
      var f = frames[i];
      // 设计稿里预览框是懒加载的：先只写 data-src，切到那一页才赋给 src
      // 皮肤页的 1:1 预览由它自己的脚本管（主题/缩放/换页），不插手
      if (f.closest && f.closest('.bigprev')) continue;
      if (f.id === 'pvframe') continue;   // 上面已单独处理（按 online/offline 切换，不再每轮重设）
      // 小人预览自己有一套（syncMascot 用启动器的 /web/…），别被这里按插件端口 8770 重写，
      // 否则插件没跑时预览直接 404 白屏
      if (f.closest && f.closest('#pvwMascot')) continue;

      var src = f.getAttribute('src') || '';
      if (!src || src === 'about:blank' || src === 'about:blank#') src = f.dataset.src || '';
      var name = frameName(f);
      if (!name) continue;

      // 记下设计稿原本的 demo 地址，插件掉线后能还原
      if (!f.dataset.orig && src && src.indexOf(OFFLINE_PAGE) < 0 &&
          src.indexOf(PLUGIN) !== 0 && /html/.test(src)) {
        f.dataset.orig = src;
      }

      var next = null;
      // 设计稿里「弹幕栏」「计分板」有几处预览是写死 http://127.0.0.1:8770/... 的，
      // 游戏没开就是白框。离线时把它们换回本地 demo 页，参数尽量保留。
      var isLiveUrl = src.indexOf(PLUGIN) === 0;
      // 弹幕栏预览不能用设计稿的 ?demo=1（那是写死的样例，看不到模拟弹幕），
      // 插件没开时一律用启动器自己供的 /web/chat.html（它读 /state）
      if (name === 'chat') {
        // 弹幕已经由启动器自己收，预览就用启动器的 /web/chat.html（读它的 /state）
        // 地址没变就别碰 src：同值 setAttribute 在浏览器里仍然会重新加载
        next = chatPreviewSrc();
        if (f.getAttribute('src') !== next) f.setAttribute('src', next);
        continue;
      }
      // 手机页预览：固定用启动器自己发的 /web/mobile.html（插件那份 + WebView 缓存
      // 会让预览停在旧版），加 ?m= 版本号破缓存
      if (name === 'mobile') {
        var msrc = '../web/mobile.html?m=3';
        if (f.getAttribute('src') !== msrc) f.setAttribute('src', msrc);
        continue;
      }
      if (lastPluginUp !== true && isLiveUrl) {
        var qs = '';
        var qi2 = src.indexOf('?');
        if (qi2 >= 0) qs = src.substring(qi2 + 1);
        else {
          var ai = src.indexOf('&');           // 见过 "…:8770/index.html&lite=1" 这种缺 ?
          if (ai >= 0) qs = src.substring(ai + 1);
        }
        qs = qs.replace(/(^|&)demo=1/g, '').replace(/(^|&)v=\d+/g, '').replace(/^&+|&+$/g, '');
        var base = DEMO_SRC[name] || OFFLINE_PAGE;
        if (base === OFFLINE_PAGE || LOCAL_DEMO_OK === false) next = OFFLINE_PAGE;
        else next = base + (qs ? '&' + qs : '');
      } else if (lastPluginUp === true) {
        // 在线：只换 origin，设计稿拼的 ?nobest= / blank= 这些参数要留着
        var q = '';
        var qi = src.indexOf('?');
        if (qi >= 0) q = src.substring(qi);
        next = PLUGIN + '/' + name + '.html' + q.replace(/[?&]demo=1/g, '').replace(/^\?&/, '?');
      } else if (LOCAL_DEMO_OK === false) {
        next = OFFLINE_PAGE;
      } else if (!f.getAttribute('src') || f.getAttribute('src') === 'about:blank') {
        // 设计稿的懒加载没跑（或跑了又被置成 about:blank）：先把 demo 页装进去
        if (LOCAL_DEMO_OK !== false && (f.dataset.src || f.dataset.orig)) {
          next = f.dataset.src || f.dataset.orig;
        }
      } else if (f.dataset.wasOnline === '1' && f.dataset.orig) {
        // 刚从在线掉回离线：还原成设计稿原来的 demo 地址，之后不再插手
        next = f.dataset.orig;
        delete f.dataset.wasOnline;
      }
      // 离线 + 本地有 web/ 素材：什么都不做——预览由设计稿自己按开关改 ?nobest= 等参数

      if (next && f.getAttribute('src') !== next) {
        f.dataset.src = next;
        f.setAttribute('src', next);
      }
      if (lastPluginUp === true) f.dataset.wasOnline = '1';
    }

    // 只在真拿占位页顶上的时候把深色预览底刷浅，别让一整块黑看着像崩了
    var showPlaceholder = lastPluginUp !== true && LOCAL_DEMO_OK === false;
    document.querySelectorAll('#pvw, .pvonly').forEach(function (el) {
      el.style.background = showPlaceholder ? '#f6f6f8' : '';
    });
  }

  /* ---------------- 插件设置页：从真 ini 生成 ---------------- */
  var PLUGIN_CFG = null;

  var SEC_LABEL = {
    general: '通用', server: '网络', feature: '功能总闸', flow: '流程识别',
    danmaku: '弹幕', bili: 'B 站', twitch: 'Twitch', songrequest: '点歌', log: '日志'
  };
  var SEC_ORDER = ['general', 'server', 'feature', 'flow', 'danmaku', 'bili', 'twitch', 'songrequest', 'log'];

  var KEY_HINT = {
    'general.enabled': '0 = 本次不启动插件，1 = 启用（改完要重开游戏）',
    'general.poll_ms': '采样周期（毫秒），默认 33ms ≈ 30Hz',
    'general.log_level': '0 关 / 1 信息 / 2 调试',
    'general.demo': '1 = 演示模式：不读游戏，模拟数据跑通 OBS 链路',
    'server.host': '127.0.0.1 只允许本机；0.0.0.0 允许手机访问',
    'server.port': 'HTTP 端口，改完要重启游戏',
    'server.web_root': '网页根目录，相对插件数据目录',
    'danmaku.platform': '启用哪些弹幕源：bili / twitch，逗号分隔',
    'danmaku.room_id': 'B 站直播间号，可填短号，插件会自动解析',
    'danmaku.allow_send': '1 = 允许网页端发弹幕（需要登录 Cookie）',
    'songrequest.max': '队列上限 1-30，叠层只显示前 4 张',
    'songrequest.owner_uid': '房主 B 站 UID，留空 = 用扫码账号',
    'twitch.channel': '频道 login，不带 #',
    'twitch.owner': '房主 Twitch login，只有他能删歌'
  };

  var TYPE_HINT = {
    'general.log_level': 'int', 'general.log_file': 'str', 'general.profile': 'str',
    'general.module': 'str', 'danmaku.room_id': 'int', 'danmaku.protover': 'int',
    'songrequest.max': 'int', 'general.poll_ms': 'int', 'server.port': 'int'
  };

  // ini 里没写这个键时插件的实际默认值（见 config/chunithm_streamkit.ini.example）
  var INI_DEFAULT = {
    'general.enabled': '1', 'general.demo': '0', 'general.log_level': '2',
    'feature.scoreboard': '1', 'feature.danmaku': '1', 'feature.songrequest': '1',
    'feature.mascot': '1', 'feature.fastlate': '1',
    'danmaku.enabled': '0', 'songrequest.enabled': '0', 'flow.enabled': '1',
    'mate-2.50.score.hook': '1', 'mate-2.50.combo.hook': '0',
    'mate-2.50.music_id.hook': '1', 'mate-2.50.difficulty.hook': '1'
  };

  function iniVal(cfg, key) {
    if (cfg && cfg.values && cfg.values[key] != null) return cfg.values[key];
    if (INI_DEFAULT[key] != null) return INI_DEFAULT[key];
    return '0';
  }

  /// 一组 ini 键必须全是 '1' 才算开启（和 iniOn 的「任一为 1」相对）
  function cfgAllOn(keys) {
    if (!PLUGIN_CFG || !PLUGIN_CFG.values) return true;
    return keys.every(function (k) { return iniVal(PLUGIN_CFG, k) === '1'; });
  }

  /// 点开关时先把自己打算写入的值记进本地模型：
  /// 启动早期还有几次 repaintFromIni（设计稿的 localStorage 恢复会晚到），
  /// 只按 ini 旧值重画会让刚点的开关闪回去。真值由随后的 loadPluginConfig 覆盖。
  function mergeLocalCfg(changes) {
    if (!PLUGIN_CFG || !PLUGIN_CFG.values) return;
    Object.keys(changes || {}).forEach(function (k) { PLUGIN_CFG.values[k] = changes[k]; });
  }

  function typeOf(v, full) {
    if (full && TYPE_HINT[full]) return TYPE_HINT[full];
    if (v === '0' || v === '1') return 'bool';
    if (/^-?\d+$/.test(v)) return 'int';
    return 'str';
  }

  /// 值级状态色：绿=当前/正常，琥珀=有差异/待处理，红=失败，灰=未配置
  function stCls(el, cls) {
    if (!el) return;
    el.classList.remove('st-ok', 'st-warn', 'st-bad', 'st-dim');
    if (cls) el.classList.add(cls);
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }

  function buildPluginPage(cfg) {
    // 参数 / 档案 / 备份都收进「插件 ini」这张卡：页面只留摘要行，编辑进弹窗
    var pb = document.getElementById('pgProfOpen');
    if (pb && !pb.dataset.csk) { pb.dataset.csk = '1'; pb.addEventListener('click', openProfilesModal); }
    var bk = document.getElementById('pgBakOpen');
    if (bk && !bk.dataset.csk) { bk.dataset.csk = '1'; bk.addEventListener('click', openBackupsModal); }
    paintProfileSummary();
    paintBackupSummary(cfg);

    var sum = document.getElementById('pgSumV');
    if (!sum) return;
    if (!cfg || cfg.need_init) {
      sum.textContent = (cfg && cfg.hint) || '还没找到插件配置';
      stCls(sum, 'st-bad');
      return;
    }
    var v = cfg.values || {};
    var parts = [];
    if (v['server.port']) parts.push('端口 ' + v['server.port']);
    if (v['danmaku.platform']) parts.push('弹幕 ' + v['danmaku.platform']);
    if (v['songrequest.max']) parts.push('点歌 ' + v['songrequest.max']);
    if (v['general.log_level'] != null) parts.push('日志 ' + v['general.log_level']);
    sum.textContent = parts.join(' · ') || '已加载';
    stCls(sum, 'st-ok');
    var btn = document.getElementById('pgOpen');
    if (btn && !btn.dataset.csk) {
      btn.dataset.csk = '1';
      btn.addEventListener('click', openParamsModal);
    }
  }

  /* ini 参数弹窗：左栏段 / 右栏键值。改的是草稿，点「写入 ini」才落盘。 */
  function openParamsModal() {
    var cfg = PLUGIN_CFG;
    if (!cfg || cfg.need_init) { toastMessage('还没找到插件配置'); return; }
    var old = document.getElementById('cskParams');
    if (old && old.parentNode) old.parentNode.removeChild(old);

    var sections = cfg.sections || [];
    var order = SEC_ORDER.filter(function (n) {
      return sections.some(function (s) { return s.name === n; });
    });
    if (!order.length) { toastMessage('这份 ini 里没有可编辑的段'); return; }

    var original = cfg.values || {};
    var draft = {};
    var curSec = order[0];
    var query = '';

    var wrap = document.createElement('div');
    wrap.id = 'cskParams';
    wrap.className = 'csk-consent pmm';
    wrap.innerHTML =
      '<div class="cc-card pmm-card" role="dialog" aria-modal="true">' +
        '<div class="cc-h"><span>插件参数</span><span class="pmm-file" id="pmmFile"></span>' +
          '<button class="pmm-x" data-pm="close" title="关闭">×</button></div>' +
        '<div class="pmm-body">' +
          '<div class="pmm-rail" id="pmmRail"></div>' +
          '<div class="pmm-main">' +
            '<div class="pmm-head">' +
              '<div class="t" id="pmmTitle"></div>' +
              '<input class="pmm-search" id="pmmSearch" placeholder="搜索：port / room / twitch …">' +
            '</div>' +
            '<div class="pmm-fields" id="pmmFields"></div>' +
            '<div class="pmm-actions">' +
              '<span class="pmm-hint" id="pmmHint"></span>' +
              '<span class="grow"></span>' +
              '<button class="sm ghost" data-pm="export">导出 ini</button>' +
              '<button class="pmm-apply" data-pm="write" disabled>写入 ini</button>' +
            '</div>' +
          '</div>' +
        '</div>' +
        '<div class="pmm-log" id="pmmLog"></div>' +
      '</div>';
    document.body.appendChild(wrap);

    var rail = document.getElementById('pmmRail');
    var fields = document.getElementById('pmmFields');
    var title = document.getElementById('pmmTitle');
    var hint = document.getElementById('pmmHint');
    var search = document.getElementById('pmmSearch');
    var writeBtn = wrap.querySelector('[data-pm="write"]');
    var fileEl = document.getElementById('pmmFile');
    var logEl = document.getElementById('pmmLog');
    fileEl.textContent = cfg.path || '';

    function keysOf(n) {
      var s = sections.filter(function (x) { return x.name === n; })[0];
      return s ? (s.keys || []) : [];
    }
    function origOf(sec, key) {
      var full = sec + '.' + key;
      if (original[full] != null) return original[full];
      var k = keysOf(sec).filter(function (x) { return x.key === key; })[0];
      return k && k.value != null ? k.value : '';
    }
    function valOf(sec, key) {
      var full = sec + '.' + key;
      if (Object.prototype.hasOwnProperty.call(draft, full)) return draft[full];
      return origOf(sec, key);
    }
    function isDirty(sec, key) { return Object.prototype.hasOwnProperty.call(draft, sec + '.' + key); }
    function totalChanges() { return Object.keys(draft).length; }
    function secChanges(n) {
      return Object.keys(draft).filter(function (k) { return k.indexOf(n + '.') === 0; }).length;
    }

    function renderRail() {
      rail.innerHTML = order.map(function (n) {
        var c = secChanges(n);
        return '<div class="pmm-sec' + (n === curSec && !query ? ' on' : '') + '" data-pm-sec="' + esc(n) + '">' +
          '<span class="n">' + esc(SEC_LABEL[n] || n) + '</span>' +
          '<span class="c">' + keysOf(n).length + '</span>' +
          (c ? '<span class="dot"></span>' : '') +
        '</div>';
      }).join('');
    }

    function rowHtml(sec, k, showSec) {
      var full = sec + '.' + k.key;
      var h = KEY_HINT[full] || k.comment || '';
      var v = valOf(sec, k.key);
      return '<div class="pmm-row' + (isDirty(sec, k.key) ? ' dirty' : '') + '" data-full="' + esc(full) + '">' +
        '<div class="k" title="' + esc(full) + '">' + esc(k.key) +
          (showSec ? '<span class="s">' + esc(sec) + '</span>' : '') + '</div>' +
        '<input class="sb-in" data-sec="' + esc(sec) + '" data-k="' + esc(k.key) + '" value="' + esc(v) + '">' +
        '<span class="t">' + typeOf(v, full) + '</span>' +
        '<span class="d" title="' + esc(h) + '">' + esc(h) + '</span>' +
      '</div>';
    }

    function renderFields() {
      if (query) {
        var q = query.toLowerCase(), rows = [];
        order.forEach(function (n) {
          keysOf(n).forEach(function (k) {
            if ((n + '.' + k.key).toLowerCase().indexOf(q) < 0) return;
            rows.push(rowHtml(n, k, true));
          });
        });
        title.textContent = '搜索「' + query + '」· ' + rows.length + ' 项';
        fields.innerHTML = rows.length ? rows.join('') : '<div class="pmm-empty">没有匹配的键</div>';
        return;
      }
      title.textContent = (SEC_LABEL[curSec] || curSec) + ' · [' + curSec + ']';
      var keys = keysOf(curSec);
      fields.innerHTML = keys.length
        ? keys.map(function (k) { return rowHtml(curSec, k); }).join('')
        : '<div class="pmm-empty">这一段没有键</div>';
    }

    function renderActions() {
      var n = totalChanges();
      writeBtn.disabled = !n;
      hint.textContent = n ? (n + ' 项改动还没写入') : '改完点右边「写入 ini」';
    }

    function renderAll() {
      renderRail(); renderFields(); renderActions();
      // 不在界面里的段（采集偏移那类）说清楚在哪儿改，别让人以为参数只有这些
      var editable = 0;
      order.forEach(function (n) { editable += keysOf(n).length; });
      var hiddenSecs = sections.filter(function (s) { return order.indexOf(s.name) < 0; })
        .map(function (s) { return s.name; });
      var hiddenKeys = sections.filter(function (s) { return order.indexOf(s.name) < 0; })
        .reduce(function (a, s) { return a + (s.keys || []).length; }, 0);
      logEl.textContent = order.length + ' 段 · ' + editable + ' 项可改' +
        (hiddenKeys ? (' · 另有 ' + hiddenKeys + ' 项（' + hiddenSecs.join('、') + '）属逆向调参，直接编辑 ini') : '') +
        ' · ' + (cfg.path || '');
    }

    wrap.addEventListener('input', function (e) {
      var t = e.target;
      if (t === search) { query = (t.value || '').trim(); renderRail(); renderFields(); return; }
      if (!t.getAttribute || t.getAttribute('data-k') == null) return;
      var sec = t.getAttribute('data-sec'), key = t.getAttribute('data-k'), full = sec + '.' + key;
      if (String(t.value) === String(origOf(sec, key))) delete draft[full];
      else draft[full] = t.value;
      var row = t.closest('.pmm-row');
      if (row) row.classList.toggle('dirty', Object.prototype.hasOwnProperty.call(draft, full));
      renderRail(); renderActions();
    });

    wrap.addEventListener('click', function (e) {
      var t = e.target;
      if (t === wrap) { close(); return; }
      var secEl = t.closest ? t.closest('[data-pm-sec]') : null;
      if (secEl) {
        curSec = secEl.getAttribute('data-pm-sec');
        query = ''; search.value = '';
        renderAll();
        return;
      }
      var b = t.closest ? t.closest('[data-pm]') : null;
      if (!b) return;
      var act = b.getAttribute('data-pm');
      if (act === 'close') { close(); return; }
      if (act === 'export') { exportIni(cfg); return; }
      if (act === 'write') { askWrite(); return; }
    });

    function askWrite() {
      var n = totalChanges();
      if (!n) return;
      var changes = {};
      Object.keys(draft).forEach(function (k) { changes[k] = draft[k]; });
      var items = Object.keys(changes).map(function (key) {
        var ov = original[key];
        return { key: key, from: ov == null ? '' : String(ov), to: String(changes[key]) };
      });
      cskConfirm({
        title: '写入 chunithm_streamkit.ini',
        okLabel: '写入文件',
        cancelLabel: '先不动',
        sections: [
          { t: '会改哪个文件', html: '<code>' + esc(cfg.path || '') + '</code>' },
          { t: '改动 ' + items.length + ' 项', html: items.map(function (it) {
              return '<div class="dvrow"><code>' + esc(it.key) + '</code>' +
                '<span class="from">' + esc(it.from === '' ? '(空)' : it.from) + '</span>' +
                '<span class="arrow">→</span>' +
                '<span class="to">' + esc(it.to === '' ? '(空)' : it.to) + '</span></div>';
            }).join('') },
          { t: '什么时候生效', html: '重启游戏之后。写前会留一份 <code>.bak-时间戳</code>。', box: true }
        ]
      }).then(function (go) {
        if (!go) return;
        postJson('/api/plugin/config', { changes: changes }).then(function (d) {
          if (!d || !d.ok) { toastMessage((d && d.error) || '写入失败', 'bad'); return; }
          toastMessage('已写入 ini（' + (d.applied || []).length + ' 项）· 重开游戏生效');
          close(true);
          loadPluginConfig();
        });
      });
    }

    function close(force) {
      var done = function () {
        if (wrap.parentNode) wrap.parentNode.removeChild(wrap);
        document.removeEventListener('keydown', onKey, true);
      };
      if (force || !totalChanges()) { done(); return; }
      cskConfirm({
        title: '还有没写入的改动',
        okLabel: '丢掉并关闭',
        cancelLabel: '回去继续',
        sections: [{ t: '会丢什么', html: totalChanges() + ' 项改动没有写进 ini，关掉就没了。' }]
      }).then(function (go) { if (go) done(); });
    }

    function onKey(e) { if (e.key === 'Escape') { e.preventDefault(); close(); } }
    document.addEventListener('keydown', onKey, true);

    renderAll();
    search.focus();
  }
  window.cskParamsOpen = function () { openParamsModal(); };   // 自检/--js 用

  function exportIni(cfg) {
    var lines = [];
    (cfg.sections || []).forEach(function (s) {
      lines.push('[' + s.name + ']');
      (s.keys || []).forEach(function (k) { lines.push(k.key + '=' + k.value); });
      lines.push('');
    });
    var blob = new Blob([lines.join('\r\n')], { type: 'text/plain;charset=utf-8' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'chunithm_streamkit.ini';
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
    toastMessage('已导出 ini');
  }

  /// 把 ini 真值画回界面（可重复调用）
  function repaintFromIni() {
    if (!PLUGIN_CFG || !PLUGIN_CFG.values) return;
    paintFeatureSwitches(PLUGIN_CFG);
    paintIniSwitches(PLUGIN_CFG);
    applyLocks();
    refreshBoardPreview();
  }

  function loadPluginConfig() {
    return getJson('/api/plugin/config').then(function (d) {
      PLUGIN_CFG = d || { ok: false, need_init: true };
      // 后端只回 sections；老代码（自检、锁定判断）按 values 取，这里补一层扁平表
      if (PLUGIN_CFG && !PLUGIN_CFG.values && Array.isArray(PLUGIN_CFG.sections)) {
        var flat = {};
        PLUGIN_CFG.sections.forEach(function (sec) {
          (sec.keys || []).forEach(function (k) {
            flat[(sec.name || '') + '.' + k.key] = k.value;
          });
        });
        PLUGIN_CFG.values = flat;
      }
      buildPluginPage(PLUGIN_CFG);
      fillProfilePage(PLUGIN_CFG);
      applyPluginPort(PLUGIN_CFG);
      repaintFromIni();
      return PLUGIN_CFG;
    }).catch(function (e) { Log2('loadPluginConfig failed: ' + (e && e.message)); });
  }

  /* ---------------- 弹幕平台卡：三段，从上到下就是使用顺序 ----------------
     ① 直播间：填号 → 连接      ② 身份：要发弹幕才登录      ③ 能力：能收 / 能发
     隐私：令牌只向服务端要「存了没有 / 多长」，界面永不回显内容；UID 只显示打码值。 */
  var DMST = { bili: {}, tw: {} };

  function dmDot(id, cls) {
    var el = document.getElementById(id);
    if (el) el.className = 'dm-dot' + (cls ? ' ' + cls : '');
  }
  function dmText(id, s) {
    var el = document.getElementById(id);
    if (el) el.textContent = s;
  }
  function dmCap(id, ok, label) {
    var el = document.getElementById(id);
    if (!el) return;
    el.className = 'dm-c ' + (ok ? 'ok' : 'off');
    el.textContent = (ok ? '✓ ' : '✗ ') + label;
  }
  function maskUid(u) {
    u = String(u || '');
    if (!u) return '—';
    if (u.length <= 5) return u.charAt(0) + '***';
    return u.slice(0, 3) + '***' + u.slice(-2);
  }

  function paintDmCard() {
    return getJson('/api/dm/status').then(function (d) {
      if (!d || !d.ok) return null;
      var b = d.bili || {}, t = d.twitch || {};
      DMST.bili = b; DMST.tw = t;

      /* ① 直播间 */
      var roomIn = document.getElementById('biliRoom');
      if (roomIn && document.activeElement !== roomIn) roomIn.value = b.room_set || (b.room ? String(b.room) : '');
      var bs = String(b.state || '');
      if (d.enabled === false) { dmDot('biliConnDot', ''); dmText('biliConnText', '已关闭 · ' + (d.off_reason || '弹幕总闸没开')); }
      else if (b.online) { dmDot('biliConnDot', 'on'); dmText('biliConnText', '已连接 · 房间 ' + b.room); }
      else if (!b.room_set) { dmDot('biliConnDot', ''); dmText('biliConnText', '未设置 · 收不到弹幕'); }
      else if (bs.indexOf('error') === 0 || bs === 'closed') { dmDot('biliConnDot', 'warn'); dmText('biliConnText', '连不上，自动重试中 · 房间 ' + b.room_set); }
      else { dmDot('biliConnDot', 'warn'); dmText('biliConnText', '连接中 · 房间 ' + b.room_set); }
      var bSave = document.getElementById('biliSave');
      if (bSave) bSave.textContent = b.online ? '换房间' : '连接';

      /* ② 身份 */
      if (b.logged_in) { dmDot('biliAccDot', 'on'); dmText('biliAccText', '已登录 · uid ' + maskUid(b.uid)); }
      else { dmDot('biliAccDot', 'warn'); dmText('biliAccText', '未登录 · 匿名收，昵称打码'); }
      var bOut = document.getElementById('biliLogout');
      if (bOut) bOut.hidden = !b.logged_in;

      /* ③ 能力 */
      dmCap('biliCapRecv', !!b.online, '收弹幕' + (b.online ? '' : (!b.room_set ? '（未设房间）' : '（等连接）')));
      dmCap('biliCapSend', !!b.can_send, '发弹幕' + (b.can_send ? '' : '（需扫码登录）'));

      /* Twitch ① 频道 */
      var chIn = document.getElementById('twChannel');
      if (chIn && document.activeElement !== chIn) chIn.value = t.channel_set || t.channel || '';
      if (d.enabled === false) { dmDot('twConnDot', ''); dmText('twConnText', '已关闭 · ' + (d.off_reason || '弹幕总闸没开')); }
      else if (t.joined) { dmDot('twConnDot', 'on'); dmText('twConnText', '已连接 · #' + (t.channel || t.channel_set)); }
      else if (!t.channel_set) { dmDot('twConnDot', ''); dmText('twConnText', '未设置 · 收不到弹幕'); }
      else { dmDot('twConnDot', 'warn'); dmText('twConnText', '连接中 · #' + t.channel_set); }
      var tSave = document.getElementById('twSave');
      if (tSave) tSave.textContent = t.joined ? '换频道' : '连接';

      /* Twitch ② 授权 */
      if (t.can_send) { dmDot('twAccDot', 'on'); dmText('twAccText', '已授权 · 可发言'); }
      else if (t.oauth_set) { dmDot('twAccDot', 'warn'); dmText('twAccText', '令牌已存 · 未通过验证'); }
      else { dmDot('twAccDot', 'warn'); dmText('twAccText', '游客 · 只读'); }
      var tOut = document.getElementById('twLogout');
      if (tOut) tOut.hidden = !t.oauth_set;
      var tBtn = document.getElementById('twTokenBtn');
      if (tBtn) tBtn.textContent = t.oauth_set ? '换令牌' : '填入令牌';

      /* ③ 能力 */
      dmCap('twCapRecv', !!t.joined, '收弹幕' + (t.joined ? '' : (!t.channel_set ? '（未设频道）' : '（等连接）')));
      dmCap('twCapSend', !!t.can_send, '发弹幕' + (t.can_send ? '' : (t.oauth_set ? '（等连接）' : '（需令牌）')));
      return d;
    }).catch(function () { return null; });
  }

  /* 保存后连接要几百毫秒，隔几拍再看，别让人对着"连接中"干等 */
  function dmRepaintSoon() {
    paintDmCard();
    setTimeout(paintDmCard, 700);
    setTimeout(paintDmCard, 1800);
    setTimeout(paintDmCard, 3500);
  }

  function dmPost(url, body, okMsg) {
    return postJson(url, body).then(function (d) {
      toastMessage(d && d.ok ? okMsg : ('失败：' + ((d && d.error) || '未知错误')));
      dmRepaintSoon();
      return d;
    }).catch(function () { toastMessage('请求没发出去'); return null; });
  }

  /* 每人点歌上限：开关 + 数字。0 = 不限（默认） */
  function bindSongLimit() {
    var row = document.getElementById('rowLimitPerUser');
    if (!row || row.dataset.csk) return;
    row.dataset.csk = '1';
    var sw = row.querySelector('.sw');
    var inp = document.getElementById('maxPerUserIn');
    var cur = 0;

    function paint(n) {
      cur = Math.max(0, Math.min(9, n | 0));
      if (sw) sw.classList.toggle('on', cur > 0);
      if (inp) {
        inp.disabled = cur === 0;
        inp.value = cur > 0 ? cur : 2;
      }
    }
    // 点歌冷却：0 = 不限；改完立刻写 ini，插件下一次读就生效
    (function () {
      var cin = document.getElementById('cooldownIn');
      if (!cin) return;
      var sent = null;
      function curVal() {
        var v = 0;
        try { v = parseInt(cin.value, 10); } catch (e) { v = 0; }
        if (isNaN(v) || v < 0) v = 0;
        if (v > 600) v = 600;
        return v;
      }
      function paint(v) { cin.value = v; sent = v; }
      function saveCool() {
        var v = curVal();
        cin.value = v;
        if (v === sent) return;
        postJson('/api/songreq/limit', { cooldown_secs: v }).then(function (d) {
          sent = v;
          toastMessage('点歌冷却：' + (v === 0 ? '不限' : v + ' 秒'));
        });
      }
      cin.addEventListener('change', saveCool);
      cin.addEventListener('blur', saveCool);
      // 初值从 ini（PLUGIN_CFG.values）里读；插件没装时就是 0
      var v0 = 0;
      try {
        var vals = (PLUGIN_CFG && PLUGIN_CFG.values) || {};
        v0 = parseInt(vals['songrequest.cooldown_secs'], 10);
        if (isNaN(v0) || v0 < 0) v0 = 0;
      } catch (e) { v0 = 0; }
      paint(v0);
    })();

    function save(n) {
      postJson('/api/songreq/limit', { max_per_user: n }).then(function (d) {
        if (d && d.ok) { paint(n); toastMessage(n > 0 ? ('每人最多 ' + n + ' 首') : '不限制每人点歌'); }
        else toastMessage('保存失败');
      }).catch(function () { toastMessage('保存失败'); });
    }

    if (sw) sw.addEventListener('click', function (e) {
      e.stopPropagation();
      save(cur > 0 ? 0 : 2);
    });
    if (inp) inp.addEventListener('change', function () {
      var n = parseInt(inp.value, 10);
      if (!n || n < 1) n = 2;
      save(n);
    });

    getJson('/api/dm/status').then(function (d) {
      var q = (d && d.songreq) || {};
      paint(q.max_per_user | 0);
    }).catch(function () { paint(0); });
  }

  function bindDmCard() {
    /* ① B站直播间 */
    var bSave = document.getElementById('biliSave');
    if (bSave && !bSave.dataset.csk) {
      bSave.dataset.csk = '1';
      bSave.addEventListener('click', function () {
        var inp = document.getElementById('biliRoom');
        var v = (inp && inp.value || '').trim();
        if (!/^\d+$/.test(v)) { if (inp) inp.focus(); toastMessage('房间号只能是数字'); return; }
        dmPost('/api/dm/save', { room: v }, '已保存，正在连接房间 ' + v);
      });
    }

    /* ② B站扫码：只画二维码，不把链接文字摆出来 */
    var qrBtn = document.getElementById('biliQrBtn');
    if (qrBtn && !qrBtn.dataset.csk) {
      qrBtn.dataset.csk = '1';
      qrBtn.addEventListener('click', function () {
        var box = document.getElementById('biliQr');
        getJson('/api/dm/login/generate').then(function (d) {
          if (!d || !d.ok) { toastMessage('二维码生成失败：' + ((d && d.error) || '网络')); return; }
          function drawQr(tries) {
            if (!box) return;
            box.textContent = '';
            box.style.background = '#fff';
            try {
              if (window.qrcode) {                 // qrcode-generator: qrcode(type, ecc)
                var q = window.qrcode(0, 'M');
                q.addData(d.url); q.make();
                box.innerHTML = q.createImgTag(4, 4);
                return;
              }
            } catch (e2) { box.textContent = '渲染失败'; return; }
            if (tries <= 0) { box.textContent = '组件未加载'; return; }
            var s = document.createElement('script');
            s.src = '/web/qrcode.min.js';
            s.onload = function () { drawQr(tries - 1); };
            s.onerror = function () { box.textContent = '组件加载失败'; };
            document.head.appendChild(s);
          }
          if (box) box.hidden = false;
          drawQr(2);
          toastMessage('用手机 B 站客户端扫码，确认后自动登录');
          var tries = 0;
          var timer = setInterval(function () {
            tries++;
            if (tries > 90) { clearInterval(timer); return; }
            getJson('/api/dm/login/poll?key=' + encodeURIComponent(d.key)).then(function (p) {
              if (!p || !p.logged_in) return;
              clearInterval(timer);
              if (box) box.hidden = true;
              toastMessage('已登录');
              postJson('/api/dm/reload', {}).then(dmRepaintSoon);
            }).catch(function () {});
          }, 2000);
        }).catch(function () { toastMessage('二维码生成失败'); });
      });
    }

    var bOut = document.getElementById('biliLogout');
    if (bOut && !bOut.dataset.csk) {
      bOut.dataset.csk = '1';
      bOut.addEventListener('click', function () {
        if (!window.confirm('清除 B 站登录凭据？')) return;
        dmPost('/api/dm/logout?type=bili', {}, '已清除 B 站登录');
      });
    }

    /* ① Twitch 频道 */
    var tSave = document.getElementById('twSave');
    if (tSave && !tSave.dataset.csk) {
      tSave.dataset.csk = '1';
      tSave.addEventListener('click', function () {
        var inp = document.getElementById('twChannel');
        var v = (inp && inp.value || '').trim().replace(/^[#@]+/, '').toLowerCase();
        if (!v) { if (inp) inp.focus(); toastMessage('先填频道名'); return; }
        if (!/^[a-z0-9_]{3,25}$/.test(v)) { toastMessage('频道名只有小写字母、数字、下划线'); return; }
        dmPost('/api/dm/save', { channel: v }, '已保存，正在连接 #' + v);
      });
    }

    /* ② Twitch 令牌：输入框平时是收起的，点了才出现，存完立刻清空 */
    var tBtn = document.getElementById('twTokenBtn');
    var tBox = document.getElementById('twTokenBox');
    var tInp = document.getElementById('twToken');
    function showToken(on) {
      if (!tBox) return;
      tBox.hidden = !on;
      if (on && tInp) { tInp.value = ''; tInp.focus(); }
    }
    if (tBtn && !tBtn.dataset.csk) {
      tBtn.dataset.csk = '1';
      tBtn.addEventListener('click', function () { showToken(tBox && tBox.hidden); });
    }
    var tCancel = document.getElementById('twCancel');
    if (tCancel && !tCancel.dataset.csk) {
      tCancel.dataset.csk = '1';
      tCancel.addEventListener('click', function () { showToken(false); });
    }
    var tApply = document.getElementById('twApply');
    if (tApply && !tApply.dataset.csk) {
      tApply.dataset.csk = '1';
      tApply.addEventListener('click', function () {
        var v = (tInp && tInp.value || '').trim();
        if (!v) { if (tInp) tInp.focus(); toastMessage('先粘贴令牌'); return; }
        dmPost('/api/dm/save', { token: v }, '令牌已保存').then(function () {
          showToken(false);
          if (tInp) tInp.value = '';
        });
      });
    }
    var tOut = document.getElementById('twLogout');
    if (tOut && !tOut.dataset.csk) {
      tOut.dataset.csk = '1';
      tOut.addEventListener('click', function () {
        if (!window.confirm('清除 Twitch 令牌？清完只能收不能发。')) return;
        dmPost('/api/dm/logout?type=twitch', {}, '已清除 Twitch 令牌');
      });
    }
  }
  /* ---------------- 预览内容开关（控制盘 → 弹幕/点歌预览） ----------------
     和计分板那页一个思路：开关不写 ini，而是往预览地址上拼参数
     （noqart / noqdiff / noplat / nouser），开着就不拼。 */
  var PREVIEW_FLAGS = [
    { id: 'rowPlat', q: 'noplat', target: 'chat' },
    { id: 'rowChatUser', q: 'nouser', target: 'chat' },
    { id: 'rowChatTime', q: 'notime', target: 'chat' },
    { id: 'rowQArt', q: 'noqart', target: 'queue' },
    { id: 'rowQDiff', q: 'noqdiff', target: 'queue' }
  ];
  function flagOn(key) {
    try { return localStorage.getItem('csk.flag.' + key) !== '0'; } catch (e) { return true; }
  }
  /* 弹幕预览：按叠层里 CHAT 卡的真实画布 452×236 等比缩放。
     以前它跟着点歌卡的身高走、又被 100% 宽度规则压过，会出现
     "卡片比框小一大圈"或者"缩成一个迷你卡"。这里由一个函数说了算。 */
  function layoutChatFrame() {
    var box = document.getElementById('pvwChat');
    if (!box) return;
    var fr = box.querySelector('iframe');
    if (!fr) return;
    var w = box.clientWidth, h = box.clientHeight;
    if (w < 60) return;
    // 缩放比例跟点歌卡一致：两张预览卡在 OBS 里是同一个场景，
    // 比例不一样会显得"弹幕卡特别大"。QSCALE 由 fitQueueEmbed() 先算好。
    // 每张预览按「自己的框宽」铺满：弹幕栏画布 452 宽、点歌卡 532 宽。
    // 以前共用 QSCALE（按 532 算），弹幕栏只占框的三分之二，右边一大片空棋盘格。
    var base = (w - 20) / 452;
    // 不缓存"尺寸没变就跳过"：设计稿那段残留脚本会改内联 width，跳过一次就再也纠不回来
    box.__baseScale = base;
    // 画布高度和点歌卡对齐（都是 300），这样两边缩放到同一比例时看着一样高。
    // 以前是按容器高度反推，结果 CHAT 被拉成竖长条，右边的 QUEUE 是横卡，一眼就不同。
    var W = 452, H = 236;   // 5 行 × 32px + banner 52 + 内边距
    var s = base;
    fr.style.width = W + 'px';
    fr.style.height = H + 'px';
    fr.style.transform = '';
    fr.style.left = '0';
    // 和点歌卡一样：靠框的上下内边距把画布居中（框高固定，zoom 不参与计算）
    fr.style.top = '0';
    // clientHeight 含 padding、等于写死的 264；getComputedStyle().height 给的是内容高，算出来会偏
    var boxHc = box.clientHeight || h;
    var padC = Math.max(4, Math.round((boxHc - H * s) / 2));
    box.style.setProperty('padding', padC + 'px 10px', 'important');
    fr.style.zoom = s;
  }

  /* ---------------- 小人页预览：嵌真页面，控件和皮肤页那套一样 ----------------
     以前这里是一个 sprite 缩略图（只显示第一帧、下半截被裁），没有缩放/拖动。
     现在直接嵌 /web/mascot.html（和 OBS 里同一个页面），再套 makePannable：
     适应 / 1:1 / ✥拖动 / 复制 / 刷新 全都有，画布按框宽铺满并居中。 */
  var MASCOT = { skin: 'act01', w: 480, h: 480, scale: 0.4 };
  var MASCOT_SCALE = 1;

  function mascotSrc() {
    // 设计稿给了完整地址就照它的（含 loopBeats / offset / speed 这些参数），
    // 这样预览和「复制 OBS 源地址」永远是同一个 URL。
    try {
      if (typeof window.__cskMascotSrc === 'function') {
        var s = window.__cskMascotSrc();
        if (s) return s;
      }
    } catch (e) {}
    return '/web/mascot.html?skin=' + encodeURIComponent(MASCOT.skin) + '&scale=' + MASCOT.scale;
  }

  function fitMascot() {
    var box = document.getElementById('pvwMascot');
    if (!box) return;
    var fr = box.querySelector('iframe');
    if (!fr) return;
    var w = box.clientWidth - 20;
    if (w < 50) return;                     // 页面还没显示
    var CW = Math.max(24, Math.round(MASCOT.w * MASCOT.scale));
    var CH = Math.max(24, Math.round(MASCOT.h * MASCOT.scale));
    var innerH = box.clientHeight - 20;
    // contain：宽高都装得下，别再按宽度硬撑把下半截顶出框
    var s = Math.min(w / CW, innerH / CH);
    MASCOT_SCALE = s;
    fr.style.width = CW + 'px';
    fr.style.height = CH + 'px';
    fr.style.zoom = s;
    fr.style.left = Math.max(0, Math.round((w - CW * s) / 2)) + 'px';
    fr.style.top = Math.max(0, Math.round((innerH - CH * s) / 2)) + 'px';
    var pad = Math.max(4, Math.round((box.clientHeight - CH * s) / 2));
    box.style.setProperty('padding', pad + 'px 10px', 'important');
    if (box.__refreshPan) box.__refreshPan();
  }

  function syncMascot(force) {
    var m = window.__cskMascot || {};
    if (m.skin) MASCOT.skin = m.skin;
    if (m.w) MASCOT.w = m.w;
    if (m.h) MASCOT.h = m.h;
    if (m.scale) MASCOT.scale = m.scale;
    var box = document.getElementById('pvwMascot');
    if (!box) return;
    var fr = box.querySelector('iframe');
    if (!fr) return;
    var want = mascotSrc();
    if (force || fr.getAttribute('src') !== want) {
      fr.dataset.cskSuspended = '';
      fr.setAttribute('src', want);
    }
    fitMascot();
  }
  window.__cskMascotSync = function () { syncMascot(false); };
  window.__cskMascotReload = function () { syncMascot(true); };

  function previewQuery(target, sep) {
    var parts = [];
    PREVIEW_FLAGS.forEach(function (f) {
      if (f.target === target && !flagOn(f.q)) parts.push(f.q + '=1');
    });
    if (!parts.length) return '';
    return (sep || '?') + parts.join('&');
  }
  /* 预览里的弹幕栏不要那个"已连接 http://…"提示框（nohint=1），
     空态由卡片自己写在卡片里。地址统一从这里出，别在两处各拼一遍。 */
  function chatPreviewSrc() {
    var q = previewQuery('chat', '?');
    return '/web/chat.html?nohint=1' + (q ? '&' + q.slice(1) : '');
  }
  function applyPreviewFlags() {
    var fr = document.querySelector('#pvwChat iframe');
    if (fr && !fr.dataset.cskSuspended) {
      var next = chatPreviewSrc();
      if (fr.getAttribute('src') !== next) fr.setAttribute('src', next);
    }
    var q = document.querySelector('#pg-live .qprev iframe');
    if (q && queueMode && !q.dataset.cskSuspended) {
      var qsrc = queueSrc(queueMode);
      if (q.getAttribute('src') !== qsrc) q.setAttribute('src', qsrc);
    }
  }
  function bindPreviewFlags() {
    PREVIEW_FLAGS.forEach(function (f) {
      var row = document.getElementById(f.id);
      if (!row) return;
      var sw = row.querySelector('.sw');
      if (sw) sw.classList.toggle('on', flagOn(f.q));
      if (row.dataset.csk) return;
      row.dataset.csk = '1';
      row.addEventListener('click', function () {
        var on = flagOn(f.q);
        try { localStorage.setItem('csk.flag.' + f.q, on ? '0' : '1'); } catch (e) {}
        if (sw) sw.classList.toggle('on', !on);
        applyPreviewFlags();
      });
    });
  }

  /* ---------------- 直播页：模拟弹幕 / 模拟点歌 / 发送框 ----------------
     设计稿的发送框只会 toast（原型）。这里接管：
       • 模拟弹幕开着 → POST /chat/simulate，写进启动器的演示弹幕，下面预览 1.2s 内跟上
       • 关着 → POST /chat/send，转给插件真发（B站/Twitch） */
  var chatSimOn = true;
  var songSimOn = true;
  function bindLiveSim() {
    var rowSim = document.getElementById('rowSim');
    var hint = document.getElementById('sendHint');
    try { chatSimOn = localStorage.getItem('csk.chat.sim') !== '0'; } catch (e) {}
    function paintSim() {
      if (rowSim) {
        var sw = rowSim.querySelector('.sw');
        if (sw) sw.classList.toggle('on', chatSimOn);
      }
      // 这里不再改 #sendHint：模拟模式已经去掉，提示文案交给设计稿/真实状态
    }
    paintSim();
    if (rowSim && !rowSim.dataset.csk) {
      rowSim.dataset.csk = '1';
      rowSim.addEventListener('click', function () {
        chatSimOn = !chatSimOn;
        try { localStorage.setItem('csk.chat.sim', chatSimOn ? '1' : '0'); } catch (e) {}
        paintSim();
      });
    }

    var inp = document.getElementById('sendIn');
    var go = document.getElementById('sendGo');
    var txt = document.getElementById('sendToTxt');
    function target() {
      var t = ((txt && txt.textContent) || '').replace('发送到', '').trim();
      if (t === 'B站') return 'bili';
      if (t === '全部') return 'all';
      return 'twitch';
    }
    function send() {
      var text = ((inp && inp.value) || '').trim();
      if (!text) { if (inp) inp.focus(); return; }
      postJson('/chat/send?msg=' + encodeURIComponent(text) + '&plat=' + encodeURIComponent(target()), {}).then(function (d) {
        toastMessage(d && d.ok ? '已发送到直播间' : ((d && d.error) || '插件没开，发不出去'));
        if (d && d.ok && inp) inp.value = '';
      });
    }
    // 设计稿在 DOMContentLoaded 里给发送按钮挂了一个只弹 toast 的原型处理，
    // 直接写 onclick 会被它覆盖（那就是"发了两边都没反应"的原因）。用捕获阶段拦下来。
    if (go && !go.dataset.csk) {
      go.dataset.csk = '1';
      go.addEventListener('click', function (e) {
        e.preventDefault();
        e.stopImmediatePropagation();
        send();
      }, true);
    }
    if (inp && !inp.dataset.csk) {
      inp.dataset.csk = '1';
      inp.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') {
          e.preventDefault();
          e.stopImmediatePropagation();
          send();
        }
      }, true);
    }

    // 模拟点歌：不再单独给输入框——跟弹幕输入框联动，
    // 发「点歌 曲名」就会走插件同一套判定（模糊多选会弹候选）
    var rowSimSong = document.getElementById('rowSimSong');
    try { songSimOn = localStorage.getItem('csk.song.sim') !== '0'; } catch (e) {}
    function paintSongSim() {
      if (!rowSimSong) return;
      var sw = rowSimSong.querySelector('.sw');
      if (sw) sw.classList.toggle('on', songSimOn);
    }
    paintSongSim();
    if (rowSimSong && !rowSimSong.dataset.csk) {
      rowSimSong.dataset.csk = '1';
      rowSimSong.addEventListener('click', function () {
        songSimOn = !songSimOn;
        try { localStorage.setItem('csk.song.sim', songSimOn ? '1' : '0'); } catch (e) {}
        paintSongSim();
      });
    }

  }

  /// 在预览框的功能按钮行里插一个刷新按钮
  function addPreviewRefresh(box, kind) {
    if (!box) return;
    // pvbar 是挂在卡片标题行里的，不在预览框内部
    // 小人页那块预览不在 .card 里（.side > .cap > .pvbar），所以再退一层找父节点
    var bar = (box.closest('.card') || box.parentElement || box).querySelector('.pvbar');
    if (!bar || bar.querySelector('[data-z="reload"]')) return;
    var btn = document.createElement('button');
    btn.dataset.z = 'reload';
    btn.textContent = '刷新';
    btn.title = kind === 'chat' ? '重新加载弹幕预览' : '重新加载点歌卡预览';
    btn.addEventListener('click', function (e) {
      e.preventDefault();
      e.stopPropagation();
      var f = box.querySelector('iframe');
      if (!f) return;
      var src = f.getAttribute('src') || f.getAttribute('data-src') || '';
      f.setAttribute('src', 'about:blank');
      setTimeout(function () { f.setAttribute('src', src); }, 60);
    });
    bar.appendChild(btn);
  }

  /* ---------------- 游戏设置页：游戏目录卡上的两个键 ----------------
     设计稿里「打开」「备份 ini」都没接线，点了没反应。备份走 /api/plugin/config 的 backup 动作，
     打开走 /api/open（不传 path 就是游戏目录）。「选择目录」「安装 · 更新插件」还没有后端，先不动。 */
  var gameDirWired = false;
  function wireGameDirCard() {
    if (gameDirWired) return;
    var openBtn = document.getElementById('stOpenDir');
    if (!openBtn) return;
    gameDirWired = true;
    openBtn.onclick = function () {
      postJson('/api/open', {}).then(function (d) {
        toastMessage(d && d.ok ? '已打开游戏目录' : ((d && d.error) || '打开失败'));
      });
    };
  }

  /* ---------------- 插件端口 → OBS 源地址 ----------------
     原来「档案」页的 OBS 清单会用 ini 里的真端口算地址，那张卡删了之后，
     端口信息归到听它们自己的页：直播页两条只读地址 + 小人页 #obsUrl。 */
  window.__cskApplyPort = applyPluginPort;   // 自查钩子（check 脚本/控制台可复核端口同步）
  function applyPluginPort(cfg) {
    var port = (cfg && cfg.values && (cfg.values['httpd.port'] || cfg.values['server.port'])) || '8770';
    document.querySelectorAll('input.pm-url').forEach(function (inp) {
      var v = inp.value || '';
      var next = v.replace(/:\d+/, ':' + port);
      if (next !== v) inp.value = next;
    });
    var obs = document.getElementById('obsUrl');
    if (obs) {
      var t = obs.textContent || '';
      var t2 = t.replace(/127\.0\.0\.1:\d+/, '127.0.0.1:' + port);
      if (t2 !== t) obs.textContent = t2;
    }
  }

  /* ---------------- 仪表盘四个开关 ↔ ini ---------------- */
  var FEATURE_MAP = [
    { id: 'masterSw', wrap: null, keys: ['general.enabled'] },
    { id: null, wrap: '#f-board', keys: ['feature.scoreboard'] },
    { id: null, wrap: '#f-danmaku', keys: ['feature.danmaku', 'danmaku.enabled'] },
    // 点歌是总闸 + 队列开关两把锁：任一为 0 插件都不收点歌，所以这里用 and 语义
    { id: null, wrap: '#f-song', keys: ['feature.songrequest', 'songrequest.enabled'], and: true },
    { id: null, wrap: '#f-mascot', keys: ['feature.mascot'] },
    // 计分板 / 直播 / 小人 三页的页面级总开关
    { id: null, wrap: '#mBoard', keys: ['feature.scoreboard'], bare: true },
    { id: null, wrap: '#mLive', keys: ['feature.danmaku'], bare: true },
    { id: null, wrap: '#mMascot', keys: ['feature.mascot'], bare: true },
    // 直播页细项
    { id: null, wrap: '#rowDm', keys: ['danmaku.enabled'] },
    { id: null, wrap: '#rowSend', keys: ['danmaku.allow_send'] },
    { id: null, wrap: '#rowSong', keys: ['songrequest.enabled'] }
  ];

  function featureEl(m) {
    return m.id ? document.getElementById(m.id) : document.querySelector(m.wrap + ' .sw');
  }

  // 选择器可能指向 .sw 本身（#masterSw），也可能指向承载它的行（#mBoard / #rowDm）
  function swOn(sel) {
    var el = document.querySelector(sel);
    if (!el) return false;
    if (el.classList.contains('sw')) return el.classList.contains('on');
    var s = el.querySelector('.sw');
    return !!(s && s.classList.contains('on'));
  }

  function setLocked(sel, on, why) {
    var el = document.querySelector(sel);
    if (!el) return;
    el.classList.toggle('locked', !!on);
    if (on) el.title = why || '先启用上级开关';
    else if (el.title === '先启用上级开关') el.title = '';
  }

  function setGroupLocked(sel, on, why) {
    var g = document.querySelector(sel);
    if (!g) return;
    g.classList.toggle('locked', !!on);
    if (on) g.title = why || '上级开关未开';
    else if (g.title === '上级开关未开') g.title = '';
  }

  /// 设计稿锁一个组时会把子开关全置 0，并把这套 0 存进 localStorage。
  /// 我的"锁"只压暗不置 0，所以历史遗留的 0 会留在存档里：上级开着、子项却全灭。
  /// 只修一次（打标记），之后遵从用户自己的选择。
  var HEAL_KEY = 'csk-lock-heal';

  function healLockZeroedOnce() {
    try {
      if (localStorage.getItem(HEAL_KEY) === 'v1') return;
      var groups = ['#gSong', '#gText', '#gDiff', '#gScore', '#gJudge'];
      groups.forEach(function (sel) {
        var g = document.querySelector(sel);
        if (!g || g.classList.contains('locked')) return;
        var sws = [].slice.call(g.querySelectorAll('.sw'));
        if (!sws.length) return;
        var allOff = sws.every(function (s) { return !s.classList.contains('on'); });
        if (allOff) sws.forEach(function (s) { s.classList.add('on'); });
      });
      localStorage.setItem(HEAL_KEY, 'v1');
      Log2('heal: restored lock-zeroed switch groups');
    } catch (e) {}
  }

  function Log2(msg) {
    try { post({ cmd: 'log', msg: msg }); } catch (e) {}
  }

  /// 按设计稿的规则重算一遍锁定态（只加 .locked，不动 .on —— 开关真假以 ini 为准）
  function applyLocks() {
    var pluginOn = swOn('#masterSw');
    [['#mBoard', '#gBoard', '启用计分板'], ['#mLive', '#gLive', '启用直播互动'],
     ['#mMascot', '#gMascot', '启用小人律动']].forEach(function (p) {
      setLocked(p[0], !pluginOn, '插件未启用');
      setGroupLocked(p[1], !pluginOn || !swOn(p[0]),
        !pluginOn ? '插件未启用' : ('先打开「' + p[2] + '」'));
    });

    // 计分板内部：卡片开关 → 它那一组
    var songInfoOff = !swOn('#swSongInfo');
    setGroupLocked('#gSong', songInfoOff, '先打开「显示歌曲信息」');
    setGroupLocked('#gText', songInfoOff || !swOn('#swMusic'), '先打开「曲目 ID」');
    setGroupLocked('#gDiff', songInfoOff || !swOn('#swMusic') || !swOn('#swDiffBar'), '先打开「显示难度」');
    setGroupLocked('#gScore', !swOn('#swScoreCard'), '先打开「显示 SCORE 卡」');
    setGroupLocked('#gJudge', !swOn('#swJudgeCard'), '先打开「显示 JUDGE 卡」');

    // 直播页：三行已经从 #gLive 拆到两张控制卡里，所以逐行锁：
    // 总开关/插件关了 → 三行全锁；接收弹幕关了 → 发送与点歌锁
    var liveRows = ['#rowDm', '#rowSend', '#rowSong'];
    var masterOff = !pluginOn || !swOn('#mLive');
    liveRows.forEach(function (sel) {
      setLocked(sel, masterOff, !pluginOn ? '插件未启用' : '先打开「启用直播互动」');
    });
    if (!masterOff) {
      var dmOn = swOn('#rowDm');
      setLocked('#rowSend', !dmOn, '需先启用接收弹幕');
      // 点歌行还受 [feature] songrequest 与 [songrequest] enabled 约束：
      // 这两个只要有一个是 0，插件侧根本不收点歌，行不锁会让人以为点了就生效
      var songGate = cfgAllOn(['feature.songrequest', 'songrequest.enabled']);
      setLocked('#rowSong', !dmOn || !songGate,
                !dmOn ? '需先启用接收弹幕' : '需先在首页启用「点歌」');
    }

    healLockZeroedOnce();

    // 仪表盘：总闸关 → 整个 featCard 锁定；弹幕关 → 点歌锁定
    // 注意 #featCard 自己也要跟着解，否则设计稿初次的 locked 会一直留着（灰+点不动）
    var grid = document.getElementById('featCard');
    if (grid) {
      grid.classList.toggle('locked', !pluginOn);
      if (pluginOn && grid.title === '插件未启用') grid.title = '';
      else if (!pluginOn) grid.title = '插件未启用';
    }
    document.querySelectorAll('#featCard .fcard').forEach(function (c) {
      c.classList.toggle('locked', !pluginOn);
    });
    if (!pluginOn) {
      var song = document.getElementById('f-song');
      if (song) song.classList.add('locked');
    } else {
      var songCard = document.getElementById('f-song');
      if (songCard) songCard.classList.toggle('locked', !document.querySelector('#f-danmaku .sw.on'));
    }
  }

  function paintFeatureSwitches(cfg) {
    if (!cfg || cfg.need_init || !cfg.values) return;
    FEATURE_MAP.forEach(function (m) {
      var el = featureEl(m);
      if (!el) return;
      var on = false;
      if (m.and) {
        on = true;
        m.keys.forEach(function (k) { if (iniVal(cfg, k) !== '1') on = false; });
      } else {
        m.keys.forEach(function (k) { if (iniVal(cfg, k) === '1') on = true; });
      }
      el.classList.toggle('on', on);
      el.title = m.keys.join(' / ') + ' = ' + (on ? '1' : '0');
    });
  }

  // 计分板页那几个开关有真 ini 键（[mate-2.50] 的 xxx.hook）
  var INI_SWITCHES = [
    { sel: '#swCombo', keys: ['mate-2.50.combo.hook'] },
    // 这两个键可能压根没进 ini（插件侧有默认值），界面要按同一默认显示，别显示成关
    { sel: '#swScoreCur', keys: ['mate-2.50.score_cur.hook'], dflt: '0' },
    { sel: '#swTheory', keys: ['mate-2.50.theory.hook'], dflt: '0' },
    { sel: '[data-collect="music"]', keys: ['mate-2.50.music_id.hook'] },
    { sel: '[data-collect="diff"]', keys: ['mate-2.50.difficulty.hook'] },
    { sel: '#swFastLate', keys: ['feature.fastlate'] },
    { sel: '[data-collect="flow"]', keys: ['flow.enabled'] }
  ];

  function paintIniSwitches(cfg) {
    if (!cfg || cfg.need_init || !cfg.values) return;
    var mapped = {};
    INI_SWITCHES.forEach(function (m) {
      var el = document.querySelector(m.sel);
      if (!el) return;
      mapped[m.sel] = 1;
      var raw = iniVal(cfg, m.keys[0]);
      if ((raw === '' || raw === null) && m.dflt !== undefined) raw = m.dflt;
      el.classList.toggle('on', raw === '1');
      el.title = m.keys[0] + ' = ' + (el.classList.contains('on') ? '1' : '0');
    });
    FEATURE_MAP.forEach(function (m) { mapped[m.id ? '#' + m.id : m.wrap] = 1; });
    mapped['#swLan'] = 1;
    paintLanSwitch(cfg);

    // 计分板页的「启用计分板」= feature.scoreboard；开着就把设计稿的"未启用"压暗去掉
    var boardOn = iniVal(cfg, 'feature.scoreboard') === '1';
    var boardSw = document.querySelector('#pg-board .sw');
    if (boardSw) {
      boardSw.classList.toggle('on', boardOn);
      boardSw.title = 'feature.scoreboard = ' + (boardOn ? '1' : '0');
    }
    if (boardOn) {
      document.querySelectorAll('#pg-board .locked').forEach(function (el) {
        el.classList.remove('locked');
        el.title = '';
      });
    }

    // 剩下没映射到 ini 的开关，别让人以为改了会生效
    document.querySelectorAll('#pages .sw').forEach(function (el) {
      var hit = false;
      Object.keys(mapped).forEach(function (k) {
        if (el.matches(k)) hit = true;
      });
      if (!hit && !el.title) el.title = '界面状态（暂未映射到 ini）';
    });
  }

  /// 允许手机/局域网 = server.host 在 0.0.0.0 与 127.0.0.1 之间切，不是 1/0
  var lanPending = null;   // 写入还没确认前，按"打算写进去的值"画，别被旧 ini 闪回去
  function paintLanSwitch(cfg) {
    var el = document.getElementById('swLan');
    if (!el) return;
    var host = lanPending || (cfg && cfg.values && cfg.values['server.host']) || '';
    var on = host === '0.0.0.0' || host === '::';
    el.classList.toggle('on', on);
    var row = document.getElementById('phNet');
    if (row) row.setAttribute('aria-checked', on ? 'true' : 'false');
    el.title = 'server.host = ' + (host || '127.0.0.1');
  }

  function initIniSwitches() {
    var lan = document.getElementById('swLan');
    var lanRow = document.getElementById('phNet');
    if (lan && lanRow && !lanRow.dataset.csk) {
      lanRow.dataset.csk = '1';
      var setLan = function (on) {
        lan.classList.toggle('on', on);
        lanRow.setAttribute('aria-checked', on ? 'true' : 'false');
      };
      setLan(lan.classList.contains('on'));
      var toggleLan = function () {
        var on = !lan.classList.contains('on');
        setLan(on);                       // 先动画面，别等网络
        var host = on ? '0.0.0.0' : '127.0.0.1';
        lanPending = host;
        mergeLocalCfg({ 'server.host': host });
        postJson('/api/plugin/config', { changes: { 'server.host': host } }).then(function (d) {
          if (!d || !d.ok) {
            lanPending = null; setLan(!on);
            toastMessage((d && d.error) || '写入 ini 失败', 'bad');
            setTimeout(loadPluginConfig, 200);
            return;
          }
          loadPluginConfig();
          setTimeout(function () { lanPending = null; loadPluginConfig(); }, 700);
          getJson('/api/status').then(function (s) {
            var running = !!(s && s.game_running);
            toastMessage('已' + (on ? '允许' : '关闭') + '局域网访问 · server.host = ' + host +
              '（重开游戏生效）' + (running ? '；游戏在跑，插件退出时可能写回旧值' : ''));
          }).catch(function () { toastMessage('已切换 · server.host = ' + host); });
        }).catch(function () {
          lanPending = null; setLan(!on);
          toastMessage('写入 ini 失败', 'bad');
          setTimeout(loadPluginConfig, 200);
        });
      };
      lanRow.addEventListener('click', function (e) {
        if (e.target && e.target.closest && e.target.closest('button, a')) return;
        toggleLan();
      });
      lanRow.addEventListener('keydown', function (e) {
        if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); toggleLan(); }
      });
    }
    // 「启用计分板」已由 FEATURE_MAP 的 #mBoard 项负责，别再绑第二个（会双写双提示）
    INI_SWITCHES.forEach(function (m) {
      var el = document.querySelector(m.sel);
      if (!el) return;
      el.addEventListener('click', function () {
        if (el.closest('.locked')) { toastMessage('先启用上级开关'); return; }
        setTimeout(function () {
          var on = el.classList.contains('on');
          var changes = {};
          changes[m.keys[0]] = on ? '1' : '0';
          mergeLocalCfg(changes);
          postJson('/api/plugin/config', { changes: changes }).then(function (d) {
            if (d && d.ok) toastMessage((on ? '已启用 · ' : '已关闭 · ') + m.keys[0] + '（重开游戏生效）');
            else toastMessage((d && d.error) || '写入 ini 失败');
            setTimeout(loadPluginConfig, 400);
          });
        }, 0);
      });
    });
  }

  function initFeatureSwitches() {
    FEATURE_MAP.forEach(function (m) {
      var el = featureEl(m);
      if (!el) return;
      // 只观察结果，不自己 toggle（data-sw 的通用绑定已负责切换）
      el.addEventListener('click', function () {
        if (!ALWAYS_CLICKABLE[el.id] && el.closest('.locked')) {
          toastMessage('先启用上级开关');
          return;
        }
        setTimeout(function () {
          var on = el.classList.contains('on');
          var changes = {};
          m.keys.forEach(function (k) { changes[k] = on ? '1' : '0'; });
          mergeLocalCfg(changes);
          postJson('/api/plugin/config', { changes: changes }).then(function (d) {
            if (d && d.ok) toastMessage((on ? '已启用 · ' : '已关闭 · ') + m.keys[0] + '（重开游戏生效）');
            else toastMessage((d && d.error) || '写入 ini 失败');
            setTimeout(loadPluginConfig, 400);
          });
        }, 0);
      });
    });
  }

  /* ---------------- 个人成绩：模拟机台登录 · 抓取成绩 ----------------
     走私服自己的协议（PowerOn + ChusanServlet），只读，不碰游戏目录。
     字段来源：服务器 = 服主给的一行；userId = 抓一次包自动带出来。 */
  var SCORE = { file: '', hits: [] };

  function scoreCardHtml() {
    return '' +
      '<div class="card-h">个人成绩 · 模拟机台登录 抓取成绩</div>' +
      '<div class="hint" style="margin:-2px 0 10px">只读：只发 PowerOn 和 GetUser* 查询，绝不写回服务器；也不会改游戏目录里的任何文件。</div>' +
      '<div class="prow"><span class="k">服务器</span>' +
        '<input id="scProfile" placeholder="servers.json 里的键名（自己填）" style="min-width:180px"></div>' +
      '<div class="prow"><span class="k">玩家 userId</span>' +
        '<input id="scUser" placeholder="不知道就点右边「扫描抓包」" style="min-width:200px"></div>' +
      '<div class="prow"><span class="k">上限条数</span>' +
        '<input id="scMax" value="4000" style="width:100px"></div>' +
      '<div style="display:flex;gap:8px;flex-wrap:wrap;margin:12px 0 8px">' +
        '<button class="btn" id="scScan">扫描抓包</button>' +
        '<button class="btn" id="scFetch">开始抓取</button>' +
        '<button class="btn" id="scApply" disabled>写入 best.json</button>' +
      '</div>' +
      '<div id="scLog" class="hint" style="white-space:pre-wrap;font-family:Consolas,monospace;font-size:12px;max-height:180px;overflow:auto"></div>';
  }

  function scLog(msg) {
    var el = document.getElementById('scLog');
    if (el) el.textContent = msg;
  }

  function initScoreCard() {
    var sec = document.getElementById('pg-plugin');
    if (!sec || document.getElementById('scoreCard')) return;
    var card = document.createElement('div');
    card.className = 'card';
    card.id = 'scoreCard';
    card.innerHTML = scoreCardHtml();
    // 插在「插件文件」卡后面：这页很长，追加到末尾用户根本看不到
    var anchor = sec.querySelector('.card');
    if (anchor && anchor.parentNode) anchor.parentNode.insertBefore(card, anchor.nextSibling);
    else sec.appendChild(card);

    var btnScan = document.getElementById('scScan');
    var btnFetch = document.getElementById('scFetch');
    var btnApply = document.getElementById('scApply');

    btnScan.onclick = function () {
      scLog('扫描 capture 里最新的 pcapng…');
      postJson('/api/score/scan', {}).then(function (d) {
        if (!d || !d.ok) { scLog((d && d.error) || '扫描失败'); return; }
        var hits = d.hits || [];
        SCORE.hits = hits;
        if (!hits.length) {
          scLog('抓到 ' + (d.at || '') + ' 的包，但里面没有 userId。\n确认抓包时进过游戏（要看到选歌界面）。');
          return;
        }
        var lines = hits.map(function (h) {
          return 'userId ' + h.userId + '  ' + (h.userName || '—') + '  ' + (h.line || '');
        });
        scLog('抓到：\n' + lines.join('\n'));
        var u = document.getElementById('scUser');
        if (u && !u.value) u.value = hits[0].userId;
      });
    };

    btnFetch.onclick = function () {
      var profile = document.getElementById('scProfile').value;
      var uid = (document.getElementById('scUser').value || '').trim();
      var max = parseInt(document.getElementById('scMax').value || '4000', 10) || 4000;
      if (!uid) { scLog('先填 userId，或点「扫描抓包」自动带出来'); return; }
      btnFetch.disabled = true;
      scLog('正在从 ' + profile + ' 拉成绩…（会先探会话，必要时补一次 PowerOn）');
      postJson('/api/score/fetch', { profile: profile, user_id: uid, max: max }).then(function (d) {
        btnFetch.disabled = false;
        if (!d || !d.ok) { scLog('抓取失败：\n' + ((d && (d.err || d.error)) || '') + '\n' + ((d && d.log) || '')); return; }
        SCORE.file = d.file || '';
        btnApply.disabled = !SCORE.file;
        scLog('抓取完成：' + (d.file || '') + '\n' + (d.log || ''));
      });
    };

    btnApply.onclick = function () {
      if (!SCORE.file) return;
      btnApply.disabled = true;
      scLog('正在合并进 best.json…');
      postJson('/api/score/apply', { file: SCORE.file }).then(function (d) {
        btnApply.disabled = false;
        scLog((d && d.ok ? '已写入 best.json\n' : '写入失败：\n') + ((d && (d.log || d.err || d.error)) || ''));
        if (d && d.ok) { loadPluginConfig(); }
      });
    };
  }

  /* ---------------- 配置档案 / ini 备份 / 日志（都在插件设置页）----------------
     原来「档案」整页 = 这三张卡 + OBS 源清单；清单里的地址/复制跟直播页、小人页完全重复，删了。
     剩下三张卡改的都是 ini，所以归到插件设置页。 */
  function fillProfilePage(cfg) {
    fillLogCard(document.getElementById('logCard'), cfg);
  }

  /* 配置档案 / ini 备份：页面上只留摘要行，列表进弹窗 */
  function paintProfileSummary() {
    var el = document.getElementById('pgProfV');
    if (!el) return;
    getJson('/api/plugin/profiles').then(function (d) {
      var items = (d && d.items) || [];
      if (!items.length) { el.textContent = '还没有档案'; stCls(el, 'st-dim'); return; }
      var cur = items.filter(function (p) { return p.active; })[0];
      el.textContent = items.length + ' 个' + (cur ? (' · 当前「' + cur.name + '」') : ' · 都和 ini 不一致');
      stCls(el, cur ? 'st-ok' : 'st-warn');
    }).catch(function () { el.textContent = '读取失败'; stCls(el, 'st-bad'); });
  }

  function paintBackupSummary(cfg) {
    var el = document.getElementById('pgBakV');
    if (!el) return;
    var list = (cfg && cfg.backups) || [];
    if (!list.length) { el.textContent = '还没有备份'; stCls(el, 'st-warn'); return; }
    el.textContent = list.length + ' 份 · 最近 ' + list[0].time;
    stCls(el, 'st-ok');
  }

  function openProfilesModal() {
    var old = document.getElementById('cskProfiles');
    if (old && old.parentNode) old.parentNode.removeChild(old);
    var wrap = document.createElement('div');
    wrap.id = 'cskProfiles';
    wrap.className = 'csk-consent pfl';
    wrap.innerHTML =
      '<div class="cc-card pfl-card" role="dialog" aria-modal="true">' +
        '<div class="cc-h"><span>配置档案</span><span class="pmm-file" id="pflFile"></span>' +
          '<button class="pmm-x" data-pf="close" title="关闭">×</button></div>' +
        '<div class="cc-body">' +
          '<div class="pfl-new"><input class="sb-in" id="pflName" placeholder="新档案名称">' +
            '<button class="sm" data-pf="save">保存当前为新档案</button></div>' +
          '<div id="pflList"><div class="hint">读取中…</div></div>' +
          '<div class="hint" style="margin-top:8px">档案 = 当前 ini 的整份副本，存在 <code id="pflDir">profiles\\</code>。' +
            '应用会覆盖 ini（写前留 .bak）；覆盖是把当前 ini 存进这个档案；删除只删副本。</div>' +
        '</div>' +
        '<div class="cc-foot"><button class="sm ghost" data-pf="close">关闭</button></div>' +
      '</div>';
    document.body.appendChild(wrap);

    var listEl = document.getElementById('pflList');
    var nameIn = document.getElementById('pflName');
    var dirEl = document.getElementById('pflDir');

    function reload() {
      getJson('/api/plugin/profiles').then(function (d) {
        if (!d || !d.ok) { listEl.innerHTML = '<div class="hint">读不到档案列表</div>'; return; }
        if (d.dir) { dirEl.textContent = d.dir; document.getElementById('pflFile').textContent = d.dir; }
        var items = d.items || [];
        listEl.innerHTML = items.length ? items.map(function (p) {
          return '<div class="pfl-row"><div><div class="n">' + esc(p.name) +
            (p.active ? '<span class="pill">当前</span>' : '') + '</div>' +
            '<div class="d">' + esc(p.time || '') + ' · ' + Math.round((p.size || 0) / 102.4) / 10 + ' KB</div></div>' +
            '<div class="acts">' +
              '<button class="sm" data-pf="apply" data-name="' + esc(p.name) + '">应用</button>' +
              '<button class="sm" data-pf="overwrite" data-name="' + esc(p.name) + '">覆盖</button>' +
              '<button class="sm ghost" data-pf="delete" data-name="' + esc(p.name) + '">删除</button>' +
            '</div></div>';
        }).join('') : '<div class="hint">还没有档案，先把当前 ini 存一份。</div>';
        paintProfileSummary();
      }).catch(function () { listEl.innerHTML = '<div class="hint">读取失败</div>'; });
    }

    function run(action, name) {
      postJson('/api/plugin/profiles', { action: action, name: name }).then(function (r) {
        toastMessage(r && r.ok
          ? ('档案' + ({ apply: '已应用', save: '已覆盖', delete: '已删除' }[action] || action))
          : ((r && r.error) || '操作失败'), r && r.ok ? '' : 'bad');
        reload();
        if (action !== 'delete') loadPluginConfig();
      });
    }

    wrap.addEventListener('click', function (e) {
      var b = e.target.closest ? e.target.closest('[data-pf]') : null;
      if (!b) return;
      var act = b.getAttribute('data-pf');
      var name = b.getAttribute('data-name') || '';
      if (act === 'close') { wrap.parentNode.removeChild(wrap); return; }
      if (act === 'save') {
        var nm = (nameIn.value || '').trim();
        if (!nm) { toastMessage('先起个档案名'); return; }
        run('save', nm);
        nameIn.value = '';
        return;
      }
      if (act === 'apply') {
        cskConfirm({
          title: '应用档案「' + name + '」',
          okLabel: '覆盖 ini',
          cancelLabel: '先不动',
          sections: [
            { t: '会做什么', html: '用 <code>' + esc(name) + '.ini</code> 整份覆盖当前的 <code>chunithm_streamkit.ini</code>，写前留 <code>.bak-时间戳</code>。' },
            { t: '什么时候生效', html: '重启游戏之后。', box: true }
          ]
        }).then(function (go) { if (go) run('apply', name); });
        return;
      }
      if (act === 'overwrite') {
        cskConfirm({
          title: '用当前 ini 覆盖「' + name + '」',
          okLabel: '覆盖档案',
          cancelLabel: '先不动',
          sections: [{ t: '会丢什么', html: '这个档案原来存的内容会被现在的 ini 整份替换掉。' }]
        }).then(function (go) { if (go) run('save', name); });
        return;
      }
      if (act === 'delete') {
        cskConfirm({
          title: '删除档案「' + name + '」',
          okLabel: '删除',
          cancelLabel: '留着',
          sections: [{ t: '只删这份副本', html: 'ini 和别的档案都不动，之后还能再存一份。' }]
        }).then(function (go) { if (go) run('delete', name); });
      }
    });

    reload();
  }

  function openBackupsModal() {
    var cfg = PLUGIN_CFG || {};
    var old = document.getElementById('cskBackups');
    if (old && old.parentNode) old.parentNode.removeChild(old);
    var items = (cfg.backups || []).slice();
    var wrap = document.createElement('div');
    wrap.id = 'cskBackups';
    wrap.className = 'csk-consent pfl';
    wrap.innerHTML =
      '<div class="cc-card pfl-card" role="dialog" aria-modal="true">' +
        '<div class="cc-h"><span>ini 备份</span><span class="pmm-file">' + esc(cfg.path || '') + '</span>' +
          '<button class="pmm-x" data-bk="close" title="关闭">×</button></div>' +
        '<div class="cc-body">' +
          '<div id="bkList"></div>' +
          '<div class="hint" style="margin-top:8px">恢复会先把当前 ini 存成新的 <code>.bak</code>，再覆盖。' +
            '「立即备份」= 现在这份 ini 再存一个 <code>.bak-时间戳</code>。</div>' +
        '</div>' +
        '<div class="cc-foot">' +
          '<button class="sm" data-bk="now">立即备份</button>' +
          '<button class="sm ghost" data-bk="close">关闭</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(wrap);

    var listEl = document.getElementById('bkList');
    function renderList() {
      listEl.innerHTML = items.length ? items.map(function (b) {
        return '<div class="pfl-row"><div><div class="n">' + esc(b.time) + '</div>' +
          '<div class="d">' + esc(b.name) + ' · ' + Math.round(b.size / 102.4) / 10 + ' KB</div></div>' +
          '<div class="acts"><button class="sm" data-bk="restore" data-name="' + esc(b.name) + '">恢复</button></div></div>';
      }).join('') : '<div class="hint">还没有备份 —— 第一次写入 ini 或点「立即备份」时生成</div>';
    }
    renderList();

    wrap.addEventListener('click', function (e) {
      var b = e.target.closest ? e.target.closest('[data-bk]') : null;
      if (!b) return;
      var act = b.getAttribute('data-bk');
      if (act === 'close') { wrap.parentNode.removeChild(wrap); return; }
      if (act === 'now') {
        b.disabled = true;
        postJson('/api/plugin/config', { backup: true }).then(function (d) {
          b.disabled = false;
          if (!d || !d.ok) { toastMessage((d && d.error) || '备份失败'); return; }
          items = (d.backups || items).slice();
          renderList();
          paintBackupSummary({ backups: items });
          toastMessage('已备份：' + (d.file || 'ini'));
        });
        return;
      }
      if (act === 'restore') {
        var name = b.getAttribute('data-name');
        cskConfirm({
          title: '用「' + name + '」还原 ini',
          okLabel: '还原',
          cancelLabel: '先不动',
          sections: [
            { t: '会做什么', html: '用这份备份覆盖当前 ini；覆盖前会再留一份现在的 <code>.bak</code>。' },
            { t: '什么时候生效', html: '重启游戏之后。', box: true }
          ]
        }).then(function (go) {
          if (!go) return;
          postJson('/api/plugin/config', { restore: true, file: name }).then(function (d) {
            toastMessage(d && d.ok ? '已还原：' + name : ((d && d.error) || '还原失败'), d && d.ok ? '' : 'bad');
            wrap.parentNode.removeChild(wrap);
            loadPluginConfig();
          });
        });
      }
    });
  }
  window.cskProfilesOpen = function () { openProfilesModal(); };   // 自检/--js 用
  window.cskBackupOpen = function () { openBackupsModal(); };

  function fillLogCard(card, cfg) {
    if (!card || !cfg || !cfg.values) return;
    var sizeEl = document.getElementById('logSize');
    if (sizeEl && cfg.log) sizeEl.textContent = '当前 ' + Math.round(cfg.log.size / 102.4) / 10 + ' KB';
    var openBtn = document.getElementById('logOpen');
    if (openBtn && cfg.dir) openBtn.onclick = function () { postJson('/api/open', { path: cfg.dir + '\\logs' }); };
  }

  /* ---------------- 计分板预览刷新 ----------------
     设计稿只给 [data-collect] / 点歌卡 / 快慢 / 连击 绑了 render()，
     曲绘 / BEST / 难度排 / 评级 / 徽章 / 歌曲信息 / SCORE 卡 / JUDGE 卡 改完不重建预览。
     这里不去复制它的 build()：点一下「显示计分方式」里已经选中的那个按钮，
     设计稿就会按当前所有开关重算一遍 URL（smode 不变，纯刷新）。 */
  function refreshBoardPreview() {
    var seg = document.querySelector('#scoreSeg button.on');
    if (!seg) return;
    // 这是"重算预览 URL"，不是用户改设置：别走 /api/ui/flags，也别弹"已保存"
    window.__cskPreviewOnly = true;
    try { seg.click(); } catch (e) {}
    finally { setTimeout(function () { window.__cskPreviewOnly = false; }, 0); }
  }

  document.addEventListener('click', function (e) {
    var sw = e.target && e.target.closest ? e.target.closest('.sw') : null;
    if (!sw) return;
    if (!sw.closest('#pg-board')) return;
    setTimeout(refreshBoardPreview, 60);
  }, false);

  /* ---------------- 仪表盘「本地成绩推分」：读真成绩表 ----------------
     数据：bin\chunithm_streamkit\web\best.json（musicId_diff → [score,…,定数,音符数,…]）
     曲名/曲师来自同目录 music_db.tsv。不需要游戏在跑。 */
  var BEST = null;

  function fmtScore(n) {
    return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  }

  // 毫秒时间戳 -> 「3 分钟前」这种相对时间
  function agoOf(ts) {
    var t = Number(ts) || 0;
    if (!t) return '—';
    var s = Math.max(0, Math.floor((Date.now() - t) / 1000));
    if (s < 60) return s + ' 秒前';
    if (s < 3600) return Math.floor(s / 60) + ' 分钟前';
    if (s < 86400) return Math.floor(s / 3600) + ' 小时前';
    return Math.floor(s / 86400) + ' 天前';
  }

  var RECENT = null;

  // 卡片只显示「最近游玩」：推分视图取消（数据仍在 best.json，只是不在仪表盘展示了）
  function renderBestRows() {
    var card = document.querySelector('.hc-score');
    if (!card) return;
    var tbody = card.querySelector('.score-tbl tbody');
    if (!tbody) return;
    var DN = ['BASIC', 'ADVANCED', 'EXPERT', 'MASTER', 'ULTIMA', 'WE'];
    var items = (RECENT && RECENT.items) || [];
    if (!items.length) {
      tbody.innerHTML = '<tr><td colspan="5" class="r-empty">还没有游玩记录 · 打完一局出现在这里</td></tr>';
      return;
    }
    // 两行一条：上面曲名 + 分数，下面难度 + 定数 + 时间。四列表格在这么窄的卡里对不齐，改成列表。
    tbody.innerHTML = items.slice(0, 8).map(function (it) {
      var df = it.difficulty | 0;
      var dcls = df === 0 ? 'b' : df === 1 ? 'a' : df === 2 ? 'e' : df === 3 ? 'm' : 'u';
      var cst = it['const'] ? '<i>' + it['const'] + '</i>' : '';
      var tag = it.aj ? '<b class="rb aj">AJ</b>' : (it.fc ? '<b class="rb fc">FC</b>' : '');
      return '<tr class="rrow"><td colspan="5">' +
        '<div class="rwrap">' +
        '<img class="rj" src="/jacket/' + (it.music_id | 0) + '" alt="" loading="lazy" ' +
          'onerror="this.style.visibility=\'hidden\'">' +
        '<div class="rbody">' +
        '<div class="rl"><span class="rn" title="' + (it.title || '') + '">' + (it.title || '') + '</span>' +
        '<span class="rs">' + fmtScore(it.score | 0) + '</span></div>' +
        '<div class="rl sub"><span class="rd"><span class="diff ' + dcls + '">' + (DN[df] || '?') + '</span>' + cst + tag + '</span>' +
        '<span class="rt">' + agoOf(it.ts) + '</span></div>' +
        '</div></div>' +
        '</td></tr>';
    }).join('');
  }

  function renderBest() {
    var card = document.querySelector('.hc-score');
    if (!card) return;

    // 标题：本地成绩推分 -> 最近游玩
    var cap = card.querySelector('.cap');
    if (cap) {
      for (var i = 0; i < cap.childNodes.length; i++) {
        var node = cap.childNodes[i];
        if (node.nodeType === 3 && node.textContent.replace(/\s/g, '')) {
          node.textContent = '最近游玩';
          break;
        }
      }
    }
    renderBestRows();
    card.classList.remove('locked');
  }

  function loadRecent() {
    return getJson('/api/plays/recent').then(function (d) {
      RECENT = d || null;
      renderBestRows();
    }).catch(function () {});
  }

  // 打完一局 / 切账号后不用重开启动器：这两张表都重新拉一遍
  function refreshScoreData() {
    loadBest();
    loadRecent();
  }
  window.__cskRefreshScore = refreshScoreData;

  loadRecent();
  setInterval(loadRecent, 30000);

  /* ---------------- 点歌卡：直接把叠层里那张 QUEUE 卡裁过来（不再自己画） ----------------
     叠层页 ?board=1 会把点歌板摆出来，位置固定在 (18,792) 532×257；
     这里放一个 1920×1080 的 iframe，缩放+位移只露那一块：
       - 游戏没开：?qdemo=1 走叠层自己的演示队列（本地固定流程）
       - 插件在线：换成 8770 的实时队列 */
  var QPANEL = { x: 18, y: 792, w: 532, h: 257 };   // 兜底值（实测自 ?board=1）
  var queueMode = null;   // 'demo' | 'live'
  var QMEAS = null;       // 运行时从 iframe 里量出来的 QUEUE 面板矩形
  var QSCALE = 1;         // 当前裁切用的缩放（给"适应/1:1/百分比"用）

  function measureQueue(fr) {
    try {
      var d = fr.contentDocument;
      if (!d) return null;
      var q = d.getElementById('queuePanel');
      if (!q) return null;
      var r = q.getBoundingClientRect();
      if (!r.width || !r.height) return null;
      return { x: r.x, y: r.y, w: r.width, h: r.height };
    } catch (e) { return null; }   // 跨源（8770 实时）就量不到，用兜底
  }

  // 计分板预览：only=board（只把 #panel 摆出来，页面尺寸=卡片尺寸）
  var boardDemo = false;
  try { boardDemo = localStorage.getItem('csk.board.demo') === '1'; } catch (e) {}

  // 默认真实状态（没歌就是 WAITING FOR SELECT）；点「演示」才用假对局
  function boardSrc(mode) {
    var extra = boardDemo ? '&demo=1' : '';
    return mode === 'live'
      ? PLUGIN + '/index.html?only=board' + extra
      : '/web/index.html?only=board' + extra;   // 不带 lite：预览要和 OBS 里一模一样（lite 会关掉卡片动画）
  }

  // 计分板预览（整页叠层）：默认显示真实状态（没歌就是 WAITING FOR SELECT），
  // 点预览栏的「演示」才加 demo=1。lite 一律不加 —— lite 会 animation:none，卡片动画全停。
  function boardPreviewSrc() {
    return '../web/index.html' + (boardDemo ? '?demo=1' : '');
  }

  // 叠层页自带的 only=queue：只把点歌卡摆出来（同一份代码/样式，改叠层这里就跟着变）
  function queueSrc(mode) {
    // 不再用本地演示数据：插件在就用插件自己的点歌卡（它自带 +N / 候选列表），
    // 插件不在就直接显示“未连接”，不拿假数据糊弄人
    // 点歌卡暂时还是启动器自己的页（队列数据待第四步搬完）
    return '/web/index.html?only=queue' + previewQuery('queue', '&');   // 不带 lite：入场/跑马灯动画都要能看见；不传 qdemo 读启动器 /state
  }

  function fitQueueEmbed() {
    var box = document.querySelector('#pg-live .qprev');
    if (!box) return;
    var fr = box.querySelector('iframe');
    if (!fr) return;
    var w = box.clientWidth - 20;   // 减去 qprev 的 10px 内边距，留出棋盘格边框
    if (w < 50) return;            // 页面还没显示（display:none）时先别算，否则 scale=0 直接白屏

    // 叠层里 QUEUE 的 y 会随"有没有歌/结算"变（面板是高的一组卡片的最后一块），
    // 所以每次 fit 都重量一次，别拿第一次的坐标吃到底
    // only=queue 页面本身就是"卡片大小"（532 宽），只要按容器宽等比缩放；
    // 高度优先问页面自己（同源能读），跨源时用 300 兜底
    var CW = 532, CH = 300;
    try {
      var d0 = fr.contentDocument;
      var h0 = d0 && (d0.documentElement.scrollHeight || (d0.body && d0.body.scrollHeight));
      if (h0 && h0 > 80) CH = Math.min(420, h0);
    } catch (e) {}
    var s = w / CW;
    QSCALE = s;
    // 用 zoom（会影响布局）而不是 transform：容器高度自动跟着卡片走，不会和下面的复制行打架
    fr.style.width = CW + 'px';
    fr.style.height = CH + 'px';
    fr.style.zoom = s;   // 平移/缩放的 transform 归 makePannable 管，这里别清
    // 画布在框里垂直居中。不用 top/margin：.qembed-frame 的 CSS 里有 top:auto !important，
    // 而且 zoom 会把这些长度一起缩放；改框的上下内边距最稳（框高固定，算出来就是渲染像素）
    fr.style.top = '0';
    fr.style.left = '0';
    // 用 CSS 里写死的高度算，别用 clientHeight（它把 padding 也算进去，来回迭代会差几像素）
    var boxHq = parseFloat(box.style.height) || parseFloat(window.getComputedStyle(box).height) || box.clientHeight;
    var padQ = Math.max(4, Math.round((boxHq - CH * s) / 2));
    box.style.setProperty('padding', padQ + 'px 10px', 'important');
    box.style.height = 'auto';
    if (box.__refreshPan) box.__refreshPan();

    layoutChatFrame();
    // 弹幕栏的百分比是 base()=QSCALE 算出来的，QSCALE 刚更新，它的标签要跟着重画
    var cb = document.getElementById('pvwChat');
    if (cb && cb.__refreshPan) cb.__refreshPan();
  }

  /* ---------------- 点歌卡：直接嵌叠层页，按主题缩放 ---------------- */

  function mountQueue(mode) {
    // 用设计稿自己的 .qprev 当容器（它不会被重建），往里塞一个 1920×1080 的叠层页
    var box = document.querySelector('#pg-live .qprev');
    if (!box) return;
    var fr = box.querySelector('iframe');
    if (!fr) {
      fr = document.createElement('iframe');
      fr.setAttribute('scrolling', 'no');
      fr.className = 'qembed-frame';
      box.appendChild(fr);
    }
    if (queueMode !== mode || !fr.getAttribute('src')) {
      queueMode = mode;
      fr.setAttribute('src', queueSrc(mode));
    }
    if (!fr.__cskFitHooked) {
      // 页面加载完成前量出来的高度是兜底值，load 之后再按真内容重排一次，
      // 否则第一次打开会留一条空白 / 卡片被裁一截
      fr.__cskFitHooked = 1;
      fr.addEventListener('load', function () { setTimeout(fitQueueEmbed, 30); });
    }
    box.classList.add('has-embed');
    fitQueueEmbed();
  }

  /// 弹幕栏预览是 8770 的跨源 iframe，父页面读不到它的内容。
  /// 自己取一份 /api/state，判断"连上了但没弹幕"还是"插件没开"，在框里给提示。
  // 预览框上不再盖小标签（遮弹幕、又与下面的说明重复）。
  // 连接状态靠这两处：卡片里的 hint 文字 + 弹幕栏自己拿不到数据时的空态提示。
  function updateChatHint(st) {
    var hint = document.getElementById('chatHint');
    if (!hint || !st) return;
    var n = st.chat && st.chat.items ? st.chat.items.length : 0;
    if (st.ok === false) hint.textContent = '插件未运行 · 启动游戏后这里自动接上实时弹幕';
    else hint.textContent = '已连接 · 最近 5 条 · 当前 ' + n + ' 条';
  }

  /// "已连接" 曾经只表示"插件在跑"，把人骗了。这里按插件日志分别说 B 站 / Twitch。
  function updatePlatformChip(cs) {
    var box = document.getElementById('pvwChat');
    if (!box) return;
    var chip = box.querySelector('.chat-chip');
    if (!chip) return;
    if (!cs || !cs.ok) return;
    var b = cs.bili && cs.bili.state, t = cs.twitch && cs.twitch.state;
    if (t === 'fail') {
      chip.textContent = (b === 'ok' ? 'B 站已连' : 'B 站 ?') + ' · Twitch 连不上';
      chip.className = 'chat-chip bad';
      chip.title = (cs.twitch.line || '');
    } else if (b === 'ok' && t === 'ok') {
      chip.className = 'chat-chip ok';
      chip.title = '';
    }
  }

  function loadBest() {
    getJson('/api/best').then(function (d) {
      if (!d || !d.ok || !d.items) {
        var card = document.querySelector('.hc-score');
        var cap = card && card.querySelector('.cap .r');
        if (cap) cap.textContent = '示例数据';
        return;
      }
      BEST = d;
      renderBest();
    }).catch(function () {});
  }

  /* ---------------- 「启动游戏时」的分辨率 = start.bat 的 DISP_* ----------------
     设计稿那两个下拉只调 /api/display（立即切换），并不改启动时用的值；
     真正在启动时切分辨率的是 bin\start.bat 里写死的 DISP_W/H/HZ。这里把它对上。 */
  var BOOT = null;

  function bootMsg(text) {
    var m = document.getElementById('dmMsg');
    if (m) m.textContent = text;
  }

  function applyBootSelection() {
    if (!BOOT || !BOOT.ok) return;
    var res = document.getElementById('dmRes'), hz = document.getElementById('dmHz');
    if (!res || !hz) return;
    var v = BOOT.w + 'x' + BOOT.h;
    if (![].slice.call(res.options).some(function (o) { return o.value === v; })) {
      var o = document.createElement('option');
      o.value = v; o.textContent = BOOT.w + '×' + BOOT.h;
      res.appendChild(o);
    }
    res.value = v;
    if (BOOT.hz) {
      if (![].slice.call(hz.options).some(function (x) { return +x.value === BOOT.hz; })) {
        var o2 = document.createElement('option');
        o2.value = BOOT.hz; o2.textContent = BOOT.hz + ' Hz';
        hz.appendChild(o2);
      }
      hz.value = String(BOOT.hz);
    }
    bootMsg('启动将使用 ' + BOOT.w + '×' + BOOT.h + ' @' + (BOOT.hz || '?') + 'Hz（start.bat）');
  }

  function saveBoot(enabled) {
    var res = document.getElementById('dmRes'), hz = document.getElementById('dmHz');
    if (!res || !hz) return;
    var p = (res.value || '').split('x');
    var body = { w: +p[0], h: +p[1], hz: +hz.value };
    if (enabled === false) body.enabled = false;
    var from = BOOT ? (BOOT.w + '×' + BOOT.h + ' @' + (BOOT.hz || '?') + 'Hz') : '未知';
    var to = body.enabled === false ? '跟随当前显示模式' : (body.w + '×' + body.h + ' @' + body.hz + 'Hz');
    cskConfirm({
      title: '改启动分辨率（写 start.bat）',
      okLabel: '写入 start.bat',
      sections: [
        { t: '改哪个文件', html: '<code>' + esc(BOOT && BOOT.path ? BOOT.path : 'bin\\start.bat') + '</code>' },
        { t: '改什么', html: 'DISP_W / DISP_H / DISP_HZ：<br><b>' + esc(from) + '</b> → <b>' + esc(to) + '</b>' },
        { t: '它是什么', html: 'start.bat 是启动脚本（起 amdaemon → 注入 chusanhook → 切显示模式 → 起游戏）。' +
            '这三行让它在启动前把桌面切到该分辨率、退出后还原，<b>与游戏内设置无关</b>。' },
        { t: '备份与还原', html: '首次修改会在启动器数据目录 <code>backups\\</code> 留一份 start.bat 备份，出问题用备份覆盖回去即可。' }
      ]
    }).then(function (go) {
    if (!go) return;
    body.confirm = true;
    postJson('/api/display/boot', body).then(function (d) {
      if (d && d.ok) {
        BOOT = { ok: true, w: d.w, h: d.h, hz: d.hz };
        bootMsg('启动将使用 ' + d.w + '×' + d.h + ' @' + d.hz + 'Hz（已写入 start.bat）');
        toastMessage('启动分辨率已改：' + d.w + '×' + d.h + ' @' + d.hz + 'Hz（下次启动生效）');
        applyBootSelection();
      } else {
        bootMsg((d && d.error) || '写 start.bat 失败');
      }
    }).catch(function () { bootMsg('启动器没响应'); });
    });
  }

  function initBootDisplay() {
    var res = document.getElementById('dmRes'), hz = document.getElementById('dmHz');
    if (!res || !hz) return;
    getJson('/api/display/boot').then(function (d) {
      if (!d || !d.ok) {
        // 没有 start.bat（测试模式未绑定目录 / 这台机器直接从 chusanApp 启动）
        // 就别摆一排按不动的下拉框，收起来说清楚。
        var row = res.closest ? res.closest('.row') : null;
        var sw = document.getElementById('dmAuto');
        var srow = sw && sw.closest ? sw.closest('.srow') : null;
        if (row) row.hidden = true;
        if (srow) srow.hidden = true;
        bootMsg('这台机器没有 start.bat：启动脚本不接管分辨率，直接用游戏内设置');
        return;
      }
      BOOT = d;
      var dp = document.getElementById('dmPathV');
      if (dp && d.path) dp.textContent = '来源：' + d.path;
      applyBootSelection();
      setTimeout(applyBootSelection, 500);   // 设计稿自己的 /api/display 回调可能后到，压一下
      setTimeout(applyBootSelection, 1200);
    }).catch(function () {});

    res.addEventListener('change', function () {
      // 先让设计稿把 Hz 选项按新分辨率刷一遍，再写 start.bat
      setTimeout(function () {
        var hzEl = document.getElementById('dmHz');
        var best = 120;
        var vals = [].slice.call(hzEl.options).map(function (o) { return +o.value; });
        if (vals.length && vals.indexOf(best) < 0) best = vals.filter(function (v) { return v <= 120; }).pop() || vals[0];
        if (vals.length) hzEl.value = String(best);
        saveBoot();
      }, 450);
    });
    hz.addEventListener('change', function () { saveBoot(); });

    var auto = document.getElementById('dmAuto');
    if (auto) auto.addEventListener('click', function () {
      setTimeout(function () { saveBoot(auto.classList.contains('on') !== false); }, 0);
    });
  }

  /* ---------------- 「显示 xx」开关 → web\ui-flags.json（对 OBS 也生效） ---------------- */
  // 开关的显示名（toast 里别直接念 key）
  var FLAG_LABEL = { perf: '流畅优先', perfauto: '对局中自动流畅', flow: '流程胶囊', queue: '点歌卡', songinfo: '歌曲信息' };
  var UI_FLAGS = [
    { id: 'swSongInfo', key: 'songinfo' },
    { id: 'swJacket', key: 'jacket' },
    { id: 'swBest', key: 'best' },
    { id: 'swDiffBar', key: 'diffbar' },
    { id: 'swRank', key: 'rank' },
    { id: 'swBadge', key: 'badge' },
    { id: 'swScoreCard', key: 'scorecard' },
    { id: 'swJudgeCard', key: 'judgecard' },
    { id: 'swQueue', key: 'queue' },
    // 判定数没有 id，只有一个 data-collect="judge" 的 .sw
    { sel: '[data-collect="judge"]', key: 'judgecount' },
    // 分数：钩子常开，这个开关只管画不画
    { id: 'swScoreVal', key: 'scorevalue' },
    { id: 'swComboVal', key: 'comboline' },
    // 右下角流程胶囊
    { id: 'swFlowPill', key: 'flow' },
    // 性能类开关（默认关：服务端的 DefaultUiFlag 把 perf / perfauto 的缺省值设成 false）
    { id: 'swPerf', key: 'perf' },
    { id: 'swPerfAuto', key: 'perfauto' }
  ];

  function flagEl(m) {
    return m.id ? document.getElementById(m.id) : document.querySelector(m.sel);
  }
  var FLAGS = null;
  // 性能类开关缺省关（和 Server.DefaultUiFlag 对齐）：配置里没这个键时不能画成"开"
  var OFF_BY_DEFAULT = { perf: 1, perfauto: 1 };
  function flagOn(k) {
    if (!FLAGS) return false;
    var v = FLAGS[k];
    if (v === undefined || v === null) return !OFF_BY_DEFAULT[k];
    return v !== false;
  }

  function paintUiFlags() {
    if (!FLAGS) return;
    UI_FLAGS.forEach(function (m) {
      var el = flagEl(m);
      if (!el) return;
      el.classList.toggle('on', flagOn(m.key));
      el.title = 'ui-flags.json · ' + m.key + ' = ' + (flagOn(m.key) ? '1' : '0');
    });
    paintScoreMode();
  }

  function paintScoreMode() {
    var seg = document.getElementById('scoreSeg');
    if (!seg || !FLAGS) return;
    var mode = FLAGS.scoremode === 'minus' ? 'minus' : 'plus';
    [].forEach.call(seg.querySelectorAll('button[data-mode]'), function (b) {
      b.classList.toggle('on', b.getAttribute('data-mode') === mode);
    });
  }

  function bindScoreMode() {
    var seg = document.getElementById('scoreSeg');
    if (!seg || seg.getAttribute('data-cs')) return;
    seg.setAttribute('data-cs', '1');
    seg.addEventListener('click', function (e) {
      var b = e.target.closest ? e.target.closest('button[data-mode]') : null;
      if (!b) return;
      if (window.__cskPreviewOnly) return;   // 预览刷新用的合成点击，不写配置
      if (seg.closest('.locked')) { toastMessage('先启用上级开关'); return; }
      var mode = b.getAttribute('data-mode') === 'minus' ? 'minus' : 'plus';
      postJson('/api/ui/flags', { scoremode: mode }).then(function (d) {
        if (d && d.ok) {
          FLAGS = d.flags || {};
          FLAGS.scoremode = d.scoremode;
          paintUiFlags();
          toastMessage('计分方式已保存：' + (mode === 'minus' ? '极限 −' : '累计 +') + '（叠层 5 秒内跟上）');
        } else {
          toastMessage((d && d.error) || '保存失败');
        }
      });
    });
  }

  function saveUiFlag(key, on) {
    var patch = {};
    patch[key] = on;
    postJson('/api/ui/flags', { flags: patch }).then(function (d) {
      if (d && d.ok) {
        FLAGS = d.flags;
        toastMessage((on ? '已开启 · ' : '已关闭 · ') + (FLAG_LABEL[key] || key) + '（OBS 5 秒内跟上）');
        paintUiFlags();
      } else {
        toastMessage((d && d.error) || '写 ui-flags.json 失败');
      }
    });
  }

  function initUiFlags() {
    getJson('/api/ui/flags').then(function (d) {
      if (!d || !d.ok) return;
      FLAGS = d.flags || {};
      FLAGS.scoremode = d.scoremode;
      paintUiFlags();
    }).catch(function () {});

    UI_FLAGS.forEach(function (m) {
      var el = flagEl(m);
      if (!el) return;
      el.addEventListener('click', function () {
        if (el.closest('.locked')) { toastMessage('先启用上级开关'); return; }
        setTimeout(function () { saveUiFlag(m.key, el.classList.contains('on')); }, 0);
      });
    });
    bindScoreMode();
  }

  // 三个预览的 iframe 是异步塞进去的，所以每次都试一遍（makePannable 自带 __pannable 去重）
  function ensurePannables() {
    makePannable(document.querySelector('#pvw'), { demo: true });
    // 和点歌卡用同一个基准比例：标签上的百分比才跟实际缩放对得上（78% 而不是 100%）
    makePannable(document.querySelector('#pvwChat'), { base: function () {
      var cb = document.getElementById('pvwChat');
      return (cb && cb.__baseScale) || 1;
    } });
    var mb = document.getElementById('pvwMascot');
    if (mb) {
      // noCopy：右侧已经有「复制 OBS 源地址」那颗大按钮，工具栏里再来一个「复制」就是重复
      makePannable(mb, { base: function () { return MASCOT_SCALE || 1; }, noCopy: true });
      var mf = mb.querySelector('iframe');
      if (mf && !mf.__cskFitHooked) {
        mf.__cskFitHooked = 1;
        mf.addEventListener('load', function () { setTimeout(fitMascot, 30); });
      }
    }
    var q = document.querySelector('#pg-live .qprev');
    if (q) {
      var oldWrap = q.querySelector('.pv-wrap');
      if (oldWrap) {                        // 旧版包过的先解掉
        var fr0 = oldWrap.querySelector('iframe');
        if (fr0) q.appendChild(fr0);
        oldWrap.remove();
      }
      // direct：只叠 transform，布局高度靠 zoom 撑着；interactive：默认让卡片自己的按钮可点
      makePannable(q, { direct: true, interactive: true, base: function () { return QSCALE; } });
      // 卡片下面那行解释文字去掉了（用户嫌吵）
    }
  }

  /* ---------------- 预览框：两种模式（操作 / 拖动缩放），互斥且可持久化 ---------------- */
  var PVMODE_KEY = 'csk.preview.mode';

  function pvKeyOf(box) {
    var card = box.closest('.card');
    var head = card && card.querySelector('.card-h, .cap');
    return (box.id || 'box') + '@' + (head ? head.textContent.trim().slice(0, 8) : '');
  }

  function makePannable(box, opts) {
    if (!box || box.__pannable) return;
    var fr = box.querySelector('iframe');
    if (!fr) return;
    box.__pannable = true;
    opts = opts || {};

    // 默认包一层（动内容不动框）；direct=true 时直接动 iframe（点歌卡用 zoom 撑布局，不能再包）
    var wrap = fr;
    if (!opts.direct) {
      wrap = document.createElement('div');
      wrap.className = 'pv-wrap';
      fr.parentNode.insertBefore(wrap, fr);
      wrap.appendChild(fr);
    }

    var st = { z: 1, x: 0, y: 0 };
    var mode = 'interact';        // interact = 操作卡片；pan = 拖动/缩放
    var bar = null;

    function baseScale() {
      if (opts.base) { try { return opts.base() || 1; } catch (e) { return 1; } }
      return 1;
    }

    function saveState() {
      try {
        localStorage.setItem(PVMODE_KEY + '.' + pvKeyOf(box),
          JSON.stringify({ mode: mode, z: st.z, x: st.x, y: st.y }));
      } catch (e) {}
    }

    function apply() {
      // 位移/缩放**不随模式复位**：拖过就记住，切回操作模式也保持；要复位点「适应」或双击
      wrap.style.transformOrigin = '0 0';
      wrap.style.transform = 'translate(' + st.x + 'px,' + st.y + 'px) scale(' + st.z + ')';
      if (bar) {
        var pctEl = bar.querySelector('span');
        if (pctEl) pctEl.textContent = Math.round(baseScale() * st.z * 100) + '%';
        var fitBtn = bar.querySelector('[data-z="fit"]');
        if (fitBtn) fitBtn.classList.toggle('on', mode !== 'pan' || (Math.abs(st.z - 1) < 0.01 && !st.x && !st.y));
        var mb = bar.querySelector('[data-z="mode"]');
        if (mb) {
          mb.classList.toggle('on', mode === 'pan');
          mb.textContent = mode === 'pan' ? '✥ 拖动中' : '✥ 拖动';
        }
      }
    }

    function setMode(m, silent) {
      mode = (m === 'pan') ? 'pan' : 'interact';
      box.classList.toggle('pan-mode', mode === 'pan');
      saveState();
      apply();
      if (!silent) {
        toastMessage(mode === 'pan'
          ? '拖动模式：滚轮缩放 / 按住拖动 / 双击复位（卡片按钮暂不可点）'
          : '操作模式：可以直接点预览里的按钮、卡片');
      }
    }

    // 控件：卡片标题右侧
    // 标题栏可能是 .card-h（直播页卡片）或 .cap（仪表盘/计分板卡片），且不一定是同一个 .card
    // —— 往上找第一个"直接子元素里带 .cap/.card-h"的祖先
    var head = null;
    for (var n = box; n && n !== document.body; n = n.parentElement) {
      var h = n.querySelector ? n.querySelector(':scope > .card-h, :scope > .cap') : null;
      if (h) { head = h; break; }
    }
    if (head && !head.querySelector('.pvbar')) {
      bar = document.createElement('div');
      bar.className = 'pvbar';
      // 顺序：缩放三件套 → 拖动 → 演示。演示单独放到最右边（虚线框），别混在缩放按钮里
      // 不再显示百分比：三个预览的基数不同（计分板 1:1、点歌卡/弹幕栏按框宽），
      // 一个数字三种含义只会让人猜；只保留「适应 / 1:1」两个状态，高亮就是当前状态。
      bar.innerHTML = '<button data-z="fit" class="on">适应</button>' +
                      '<button data-z="100">1:1</button>' +
                      '<button data-z="mode" class="mode" title="操作 / 拖动缩放">✥ 拖动</button>' +
                      (opts.noCopy ? '' : '<button data-z="copy" title="复制这块预览的地址（含当前开关参数）">复制</button>') +
                      (opts.demo ? '<button data-z="demo" class="demo' + (boardDemo ? ' on' : '') +
                        '" title="用假对局预览（只影响这块预览，OBS 里永远读真实状态）">' +
                        (boardDemo ? '演示中' : '演示') + '</button>' : '');
      head.appendChild(bar);
      bar.addEventListener('click', function (e) {
        var b = e.target.closest('button');
        if (!b) return;
        if (b.dataset.z === 'demo') {
          boardDemo = !boardDemo;
          try { localStorage.setItem('csk.board.demo', boardDemo ? '1' : '0'); } catch (e) {}
          b.classList.toggle('on', boardDemo);
          b.textContent = boardDemo ? '演示中' : '演示';
          var pf = document.getElementById('pvframe');
          if (pf) {
            var u = lastPluginUp === true ? boardSrc('live') : boardPreviewSrc();
            // 设计稿那段「开关联动预览」脚本拿 dataset.src 当基准，这里必须同步，
            // 否则它会把旧地址（可能带 demo=1）写回去 —— 就是「切个开关突然变演示」的原因
            pf.dataset.src = u;
            pf.dataset.demo = boardDemo ? '1' : '0';
            pf.setAttribute('src', u);
          }
          toastMessage(boardDemo ? '演示：假对局（按物量匀速涨分，跑完自动换下一首）' : '真实状态：没歌时显示 WAITING FOR SELECT');
          return;
        }
        if (b.dataset.z === 'copy') {
          // 把这块预览的绝对地址（带当前开关参数）丢进剪贴板，方便直接粘到 OBS / 浏览器
          var cf = box.querySelector('iframe');
          var cu = cf ? (cf.src || cf.getAttribute('src') || '') : '';
          if (!cu) { toastMessage('这块预览还没加载完'); return; }
          try {
            navigator.clipboard.writeText(cu).then(function () {
              toastMessage('已复制预览地址');
            }, function () { toastMessage(cu); });
          } catch (e2) { toastMessage(cu); }
          return;
        }
        if (b.dataset.z === 'mode') { setMode(mode === 'pan' ? 'interact' : 'pan'); return; }
        if (mode !== 'pan') setMode('pan', true);     // 点适应/1:1 自动进拖动模式
        if (b.dataset.z === 'fit') { st.z = 1; st.x = 0; st.y = 0; }
        else { st.z = Math.min(6, 1 / baseScale()); st.x = 0; st.y = 0; }
        saveState();
        apply();
      });
    }

    // 滚轮缩放：只有拖动模式才接管
    box.addEventListener('wheel', function (e) {
      if (mode !== 'pan') return;
      e.preventDefault();
      var r = box.getBoundingClientRect();
      var mx = e.clientX - r.left, my = e.clientY - r.top;
      var k = Math.exp(-e.deltaY / 500);
      var nz = Math.min(6, Math.max(0.15, st.z * k));
      var ratio = nz / st.z;
      st.x = mx - (mx - st.x) * ratio;
      st.y = my - (my - st.y) * ratio;
      st.z = nz;
      apply();
    }, { passive: false });

    // 拖动：只有拖动模式才响应
    var drag = null;
    box.addEventListener('mousedown', function (e) {
      if (mode !== 'pan' || e.button !== 0) return;
      drag = { x: e.clientX, y: e.clientY, ox: st.x, oy: st.y };
      box.classList.add('dragging');
      e.preventDefault();
    });
    window.addEventListener('mousemove', function (e) {
      if (!drag || mode !== 'pan') return;
      st.x = drag.ox + (e.clientX - drag.x);
      st.y = drag.oy + (e.clientY - drag.y);
      apply();
    });
    window.addEventListener('mouseup', function () {
      if (!drag) return;
      drag = null;
      box.classList.remove('dragging');
    });
    box.addEventListener('dblclick', function () {
      if (mode !== 'pan') return;
      st.z = 1; st.x = 0; st.y = 0; saveState(); apply();
    });

    // 恢复上次的模式 + 位移/缩放（默认：操作模式、原始比例）
    var savedMode = 'interact', savedT = null;
    try {
      var raw = localStorage.getItem(PVMODE_KEY + '.' + pvKeyOf(box));
      if (raw && raw.charAt(0) === '{') {
        var o = JSON.parse(raw);
        savedMode = o.mode === 'pan' ? 'pan' : 'interact';
        // 只恢复"操作 / 拖动"这个模式，不恢复缩放和位移：
        // 以前把 z/x/y 一起存回来，上次拖过的 78% 会在下次打开时原样出现，
        // 于是"刚打开就看着不对劲"，两张预览卡的百分比还各不一样。
        st.z = 1; st.x = 0; st.y = 0;
      } else if (raw) savedMode = raw;
    } catch (e) {}
    setMode(savedMode, true);

    box.__refreshPan = apply;
    box.__setMode = setMode;
    box.__bar = bar;
    box.__state = function () {
      return { mode: mode, z: st.z, x: st.x, y: st.y,
               pe: (fr.ownerDocument.defaultView || window).getComputedStyle(fr).pointerEvents,
               transform: wrap.style.transform || 'none',
               bar: !!bar, direct: !!opts.direct };
    };
  }

  /* ---------------- 预览自检：给 check-previews.py 用 ---------------- */
  window.__cskPreviewAudit = function () {
    var boxes = [
      { name: 'board', box: document.querySelector('#pvw') },
      { name: 'chat', box: document.querySelector('#pvwChat') },
      { name: 'queue', box: document.querySelector('#pg-live .qprev') }
    ];
    return boxes.map(function (it) {
      var b = it.box;
      if (!b || !b.__state) return { name: it.name, ok: false, why: 'not-mounted' };
      var s = b.__state();
      var out = {
        name: it.name, ok: true, bar: !!b.__bar, mode: s.mode,
        pe: s.pe, transform: s.transform, direct: !!s.direct
      };
      if (b.__setMode) {           // 切到拖动模式再切回来，检查互斥
        b.__setMode('pan', true);
        var sp = b.__state();
        out.pan = { mode: sp.mode, pe: sp.pe, transform: sp.transform };
        b.__setMode('interact', true);
        var si = b.__state();
        out.back = { mode: si.mode, pe: si.pe, transform: si.transform };
      }
      return out;
    });
  };

  /* ---------------- 自检：DOM 真值 vs ini 真值 + 锁定规则 ---------------- */
  // 由 --js 或 check-ui.py 调用；结果写进 launcher.log 并返回给调用方
  window.__cskAudit = function () {
    var cfg = PLUGIN_CFG;
    var out = { ready: !!(cfg && (cfg.values || cfg.sections)), mappings: [], locks: [], failures: [] };
    if (!out.ready) return out;

    function swEl(sel) {
      var el = document.querySelector(sel);
      if (!el) return null;
      return el.classList.contains('sw') ? el : el.querySelector('.sw');
    }
    function domOn(sel) {
      var s = swEl(sel);
      return s ? s.classList.contains('on') : null;
    }
    function iniOn(keys) {
      return keys.some(function (k) { return iniVal(cfg, k) === '1'; });
    }
    function iniAllOn(keys) {
      return keys.every(function (k) { return iniVal(cfg, k) === '1'; });
    }
    function locked(sel) {
      var el = document.querySelector(sel);
      return el ? el.classList.contains('locked') : null;
    }

    // 必要配置指示器：自检只关心「在不在、几项、几项没就绪」，文案不测
    // 必要配置指示灯（标题栏）：自检只关心「在不在、几项没就绪、点开能不能列出条目」
    var tb = document.getElementById('tbReady');
    out.indicator = null;
    if (tb) {
      if (!document.getElementById('readyPanel')) tb.click();      // 点开面板再读，否则文案还是占位符
      var panel = document.getElementById('readyPanel');
      out.indicator = {
        present: true,
        text: (tb.textContent || '').trim(),
        items: panel ? panel.querySelectorAll('.rc-node').length : 0,
        bad: panel ? panel.querySelectorAll('.rc-node.off').length : -1
      };
      if (panel) panel.hidden = true;
      out.ready = out.ready;   // 保留原来的「ini 加载完」布尔，不动
    }

    var TABS = [
      ['#masterSw', ['general.enabled']],
      ['#f-board .sw', ['feature.scoreboard']],
      ['#f-danmaku .sw', ['feature.danmaku', 'danmaku.enabled']],
      ['#f-song .sw', ['feature.songrequest', 'songrequest.enabled'], true],   // and 语义，和 FEATURE_MAP 一致
      ['#f-mascot .sw', ['feature.mascot']],
      ['#mBoard .sw', ['feature.scoreboard']],
      ['#mLive .sw', ['feature.danmaku']],
      ['#mMascot .sw', ['feature.mascot']],
      ['#rowDm .sw', ['danmaku.enabled']],
      ['#rowSend .sw', ['danmaku.allow_send']],
      ['#rowSong .sw', ['songrequest.enabled']],
      ['#swCombo', ['mate-2.50.combo.hook']],
      ['#swFastLate', ['feature.fastlate']],
      ['[data-collect="score"]', ['mate-2.50.score.hook']],
      ['[data-collect="music"]', ['mate-2.50.music_id.hook']],
      ['[data-collect="diff"]', ['mate-2.50.difficulty.hook']],
      ['[data-collect="flow"]', ['flow.enabled']]
    ];

    TABS.forEach(function (t) {
      var dom = domOn(t[0]);
      var want = t[2] ? iniAllOn(t[1]) : iniOn(t[1]);
      var row = { sel: t[0], keys: t[1], dom: dom, want: want, ok: dom === want };
      out.mappings.push(row);
      if (dom === null) out.failures.push('找不到开关 ' + t[0]);
      else if (!row.ok) out.failures.push('开关不一致 ' + t[0] + ' DOM=' + dom + ' ini=' + want);
    });

    // 锁定规则：用 ini 真值算"应该锁不锁"，和实际 class 比
    var pluginOn = iniOn(['general.enabled']);
    var songInfoOn = domOn('#swSongInfo');   // 未映射到 ini，以 DOM 为准
    var musicOn = domOn('#swMusic');
    var diffBarOn = domOn('#swDiffBar');
    var RULES = [
      ['#featCard', !pluginOn],
      ['#mBoard', !pluginOn],
      ['#gBoard', !pluginOn || !iniOn(['feature.scoreboard'])],
      ['#mLive', !pluginOn],
      ['#gLive', !pluginOn || !iniOn(['feature.danmaku'])],
      ['#mMascot', !pluginOn],
      ['#gMascot', !pluginOn || !iniOn(['feature.mascot'])],
      // 直播页三行已拆到两张控制卡：总开关/插件关了全锁，接收弹幕关了另外两行锁
      ['#rowDm', !pluginOn || !iniOn(['feature.danmaku'])],
      ['#rowSend', !pluginOn || !iniOn(['feature.danmaku']) || !iniOn(['danmaku.enabled'])],
      // 点歌行同时受总闸与自己的开关约束（以前只带 feature.danmaku，总闸关了这行还能点）
      ['#rowSong', !pluginOn || !iniOn(['feature.danmaku']) || !iniOn(['feature.songrequest']) || !iniOn(['songrequest.enabled'])],
      ['#gSong', !!songInfoOn === false],
      ['#gText', !songInfoOn || !musicOn],
      ['#gDiff', !songInfoOn || !musicOn || !diffBarOn],
      ['#gScore', domOn('#swScoreCard') === false],
      ['#gJudge', domOn('#swJudgeCard') === false]
    ];
    RULES.forEach(function (r) {
      var act = locked(r[0]);
      // 不存在的容器不算错（比如某些页面没有该分组）
      if (act === null) { out.locks.push({ sel: r[0], expect: r[1], actual: null, skipped: true }); return; }
      out.locks.push({ sel: r[0], expect: r[1], actual: act, ok: act === r[1] });
      if (act !== r[1]) out.failures.push('锁定不一致 ' + r[0] + ' 期望=' + r[1] + ' 实际=' + act);
    });

    return out;
  };

  /* ---------------- 插件安装 · 体检 ----------------
     verdict 翻成人话只要一张表；真正的复制与写 ini 在 Server.cs 的 /api/plugin/install，
     ini 与登录/点歌这些用户数据服务端不覆盖，这里只负责确认、反馈与重画。 */
  var VERDICT_TEXT = {
    not_installed: ['插件还没装', '游戏目录 bin\\ 下没有 chunithm_streamkit.asi，点「安装 · 更新插件」放进去。'],
    not_loaded: ['插件没被加载', 'asi 在，但插件不应答 /diag。看 loader（chusanhook / segatools）装没装、游戏起没起。'],
    hooks_missing: ['插件活着但 hook 没装上', '游戏版本和 profile 对不上，看 logs\\chunithm_streamkit.log 里带 hook 那几行。'],
    ok: ['插件就绪', '三项核心 hook 都装上了，叠层与点歌可用。']
  };

  var LAST_STATUS = null;

  function paintDoctor(d) {
    if (!d || !d.ok) return;
    // 设置页四张卡的详细状态由 paintSettings() 统一填；这里只管首页轮播第一张的现状摘要
    // 首页轮播第一张换成现状摘要（其余几张是固定提示，不动）
    var slide = document.querySelector('#adTrack .ad-slide');
    if (!slide) return;
    // 游戏没在跑时 ASI 本来就不会被加载：这时候别报成"没被加载/待处理"，那是正常待命。
    // 注意别用下面才声明的 t/dd/tag —— var 提升会让它们是 undefined，写了等于没写。
    var running = !!(LAST_STATUS && LAST_STATUS.game_running);
    if (!running && d.verdict === 'not_loaded') {
      var tIdle = slide.querySelector('.ad-t'), dIdle = slide.querySelector('.ad-d'), gIdle = slide.querySelector('.ad-tag');
      if (tIdle) tIdle.textContent = '插件待命';
      if (dIdle) dIdle.textContent = '游戏没在跑，启动后插件会自动加载；下面是上次的检查结果。';
      if (gIdle) { gIdle.textContent = '待命'; gIdle.className = 'ad-tag'; }
      return;
    }
    var v = VERDICT_TEXT[d.verdict] || ['插件状态未知', ''];
    var t = slide.querySelector('.ad-t'), dd = slide.querySelector('.ad-d'), tag = slide.querySelector('.ad-tag');
    if (t) t.textContent = v[0];
    if (dd) dd.textContent = v[1];
    if (tag) {
      tag.textContent = d.verdict === 'ok' ? '正常' : (d.verdict === 'hooks_missing' ? '注意' : '待处理');
      tag.className = 'ad-tag' + (d.verdict === 'ok' ? ' ok' : (d.verdict === 'hooks_missing' ? ' warn' : ''));
    }
  }

  function refreshDoctor() {
    return getJson('/api/plugin/doctor').then(function (d) {
      if (d && d.ok) paintDoctor(d);
      return d;
    }).catch(function () { return null; });
  }

  /// 统一的确认卡：所有"要动游戏文件"的动作都用这一层，不用系统 confirm。
  /// 返回 Promise<boolean>，resolve(true) 才会继续。
  function cskConfirm(opts) {
    return new Promise(function (resolve) {
      var old = document.getElementById('cskConsent');
      if (old && old.parentNode) old.parentNode.removeChild(old);

      var wrap = document.createElement('div');
      wrap.id = 'cskConsent';
      wrap.className = 'csk-consent';

      var body = '';
      (opts.sections || []).forEach(function (sec) {
        body += '<div class="cc-sec' + (sec.box ? ' cc-sum' : '') + '">' +
                '<div class="cc-t">' + esc(sec.t || '') + '</div>' +
                '<div class="cc-d">' + (sec.html || esc(sec.d || '')) + '</div></div>';
      });

      wrap.innerHTML =
        '<div class="cc-card" role="dialog" aria-modal="true">' +
          '<div class="cc-h">' + esc(opts.title || '请确认') + '</div>' +
          '<div class="cc-body">' + body + '</div>' +
          '<div class="cc-foot">' +
            '<button class="sm ghost" data-cc="cancel">' + esc(opts.cancelLabel || '取消') + '</button>' +
            '<button class="sm pri" data-cc="ok">' + esc(opts.okLabel || '继续') + '</button>' +
          '</div>' +
        '</div>';
      document.body.appendChild(wrap);

      var done = false;
      function finish(v) {
        if (done) return;
        done = true;
        if (wrap.parentNode) wrap.parentNode.removeChild(wrap);
        document.removeEventListener('keydown', onKey);
        resolve(v);
      }
      function onKey(e) { if (e.key === 'Escape') finish(false); }
      document.addEventListener('keydown', onKey);
      wrap.addEventListener('click', function (e) {
        if (e.target === wrap) { finish(false); return; }
        var b = e.target.closest ? e.target.closest('[data-cc]') : null;
        if (!b) return;
        finish(b.getAttribute('data-cc') === 'ok');
      });
      var okBtn = wrap.querySelector('[data-cc="ok"]');
      if (okBtn) okBtn.focus();
    });
  }
  window.cskConfirm = cskConfirm;   // 设计稿里的按钮也能用同一套卡

  /// 装之前必须让用户看清楚：这东西是什么、会动游戏什么、有什么风险。
  /// 不弹这层就直接往游戏目录写 DLL，属于替用户做主。
  function showInstallConsent(plan, onOk) {
    var old = document.getElementById('cskConsent');
    if (old) old.parentNode.removeChild(old);

    var c = plan.counts || {};
    var wrap = document.createElement('div');
    wrap.id = 'cskConsent';
    wrap.className = 'csk-consent';
    wrap.innerHTML =
      '<div class="cc-card" role="dialog" aria-modal="true">' +
        '<div class="cc-h">装插件之前，请先看清楚</div>' +
        '<div class="cc-body">' +
          '<div class="cc-sec"><div class="cc-t">它是什么</div>' +
            '<div class="cc-d">CHUNITHM Streamkit 的 <b>ASI 插件</b>（<code>chunithm_streamkit.asi</code>）。' +
            '它作为 DLL 被游戏的 ASI loader 加载进 <code>chusanApp.exe</code> 进程，' +
            '<b>只读游戏内存</b>，把判定 / 进度 / 成绩 / 点歌队列 / 小人律动推给本机网页叠层和 OBS。' +
            '它不会修改游戏文件、不写你的存档。</div></div>' +
          '<div class="cc-sec"><div class="cc-t">会动游戏里什么</div>' +
            '<div class="cc-d">往 <code>' + esc(plan.game_bin || '') + '</code> 写入：' +
            'asi 本体（bin 根目录）、一份 ini（缺失时才生成）、曲库/别名与 web 叠层页面（数据目录）。' +
            'ini、登录凭据、点歌队列这些用户数据<b>不会被覆盖</b>。</div></div>' +
          '<div class="cc-sec"><div class="cc-t">风险</div>' +
            '<div class="cc-d">以注入方式运行在游戏进程里：<b>游戏更新后可能失效或崩溃</b>；' +
            '反作弊 / 线上环境可能把内存读取视为违规，后果自负；' +
            '崩溃时游戏会跟着退出。卸载 = 删掉那个 asi 文件，游戏回到原样。</div></div>' +
          '<div class="cc-sec cc-sum"><div class="cc-t">这次会写</div>' +
            '<div class="cc-d">新增 ' + (c.create | 0) + ' 个 · 更新 ' + (c.replace | 0) + ' 个 · 跳过 ' +
            ((c.same | 0) + (c.keep | 0)) + ' 个<br>数据目录 ' + esc(plan.data_dir || '') + '</div></div>' +
        '</div>' +
        '<div class="cc-foot">' +
          '<button class="sm ghost" data-cc="cancel">取消</button>' +
          '<button class="sm pri" data-cc="ok">我已了解这些影响和风险，安装</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(wrap);

    function close() { if (wrap.parentNode) wrap.parentNode.removeChild(wrap); document.removeEventListener('keydown', esc2); }
    function esc2(e) { if (e.key === 'Escape') close(); }
    document.addEventListener('keydown', esc2);
    wrap.addEventListener('click', function (e) {
      if (e.target === wrap) { close(); return; }
      var b = e.target.closest ? e.target.closest('[data-cc]') : null;
      if (!b) return;
      if (b.getAttribute('data-cc') === 'cancel') { close(); return; }
      close();
      onOk();
    });
  }

  function installPlugin() {
    // 多份启动器共存：asi 已被别的启动器装过时先问一句，别默默覆盖
    getJson('/api/plugin/doctor').then(function (doc) {
      if (doc && doc.asi_foreign) {
        cskConfirm({
          title: '这个 asi 已经是别的启动器装的',
          okLabel: '接管并安装到当前启动器',
          cancelLabel: '算了',
          sections: [
            { t: '现在的情况',
              html: '游戏目录里的 <code>chunithm_streamkit.asi</code> 不是当前这份启动器装的，' +
                    '它读的配置可能在另一个目录。' },
            { t: '接管会做什么',
              html: '用当前启动器这份 asi 覆盖它，并把配置指到 <code>' + (doc.paths && doc.paths.config_dir ? doc.paths.config_dir : '当前启动器的 data\\plugin-cfg') + '</code>。' },
            { t: '要注意',
              html: '另一份启动器之后再用时，会看到「asi 是别人装的」提示，可以同样接管回来。' }
          ]
        }).then(function (go) {
          if (go) doInstall();
        });
        return;
      }
      doInstall();
    }).catch(function () { doInstall(); });
  }

  function doInstall() {
    getJson('/api/plugin/install').then(function (plan) {
      if (!plan || !plan.ok) {
        toastMessage('装不了：' + (((plan && plan.errors) || []).join('；') || '没有拿到安装计划'));
        return;
      }
      showInstallConsent(plan, function () {
      toastMessage('正在安装…');
      postJson('/api/plugin/install', { dry_run: false }).then(function (d) {
        if (!d) { toastMessage('安装失败：没有响应'); return; }
        if (!d.ok) { toastMessage('安装失败：' + ((d.errors || []).join('；') || '未知错误')); return; }
        var k = d.counts || {};
        toastMessage('已安装 · 新增 ' + (k.create | 0) + ' 更新 ' + (k.replace | 0) + ' 跳过 ' +
                     ((k.same | 0) + (k.keep | 0)) + ' · ' + (d.restart || '重开游戏生效'));
        loadPluginConfig();
        refreshDoctor();
        refreshReady();
      });
      });
    }).catch(function () { toastMessage('取安装计划失败'); });
  }

  function uninstallPlugin() {
    getJson('/api/plugin/uninstall').then(function (plan) {
      if (!plan || !plan.ok) {
        toastMessage('拿不到卸载计划：' + (((plan && plan.errors) || []).join('；') || '未知'));
        return;
      }
      var del = (plan.files || []).filter(function (f) { return f.action === 'delete'; });
      if (!del.length) { toastMessage('没装插件：游戏目录里没有 asi'); return; }
      var msg = '要从游戏目录删掉这些吗？\n\n' + del.map(function (f) { return '  ' + f.path; }).join('\n') +
                '\n\nini 会保留（先「备份 ini」更稳）。';
      if (!window.confirm(msg)) return;
      // 第二问：数据目录要不要连根删。默认保留 —— 里面有登录凭据、点歌队列、曲库
      var withData = window.confirm('数据目录也一起删吗？\n\n' + (plan.data_dir || '') +
        '\n\n里面有 B 站登录凭据、点歌队列、曲库（music_db.tsv）。\n' +
        '删除后要重新扫码、重新拉曲库。\n\n确定 = 一起删；取消 = 保留（推荐）');
      postJson('/api/plugin/uninstall', { dry_run: false, remove_data: withData }).then(function (d) {
        if (!d) { toastMessage('卸载失败：没有响应'); return; }
        if (!d.ok) { toastMessage('卸载失败：' + ((d.errors || []).join('；') || '未知错误')); return; }
        toastMessage('已卸载 · 删了 ' + (d.deleted | 0) + ' 个文件' +
                     (withData ? '，数据目录已清空' : '（ini 与数据保留）') + ' · ' + (d.restart || '重开游戏生效'));
        refreshDoctor();
        refreshReady();
      });
    }).catch(function () { toastMessage('取卸载计划失败'); });
  }

  function initPluginInstall() {
    var btn = document.getElementById('stInstall');
    if (btn && !btn.dataset.csk) {
      btn.dataset.csk = '1';
      btn.addEventListener('click', installPlugin);
    }
    var un = document.getElementById('stUninstall');
    if (un && !un.dataset.csk) {
      un.dataset.csk = '1';
      un.addEventListener('click', uninstallPlugin);
    }

    // ① 游戏目录：填路径 → 应用
    // ① 游戏目录：浏览… 弹系统对话框，选完直接应用
    var browse = document.getElementById('stBrowse');
    if (browse && !browse.dataset.csk) {
      browse.dataset.csk = '1';
      browse.addEventListener('click', function () {
        postJson('/api/pick-folder', {}).then(function (d) {
          if (!d || !d.ok) { if (!(d && d.canceled)) toastMessage('没选到目录'); return; }
          var inp = document.getElementById('stGamePath');
          if (inp) inp.value = d.path;
          postJson('/api/gamebin', { path: d.path }).then(function (r) {
            toastMessage(r && r.ok ? ('游戏目录已设为 ' + r.game_bin) : ('没设成功：' + ((r && r.error) || '未知')));
            if (r && r.ok) { loadPluginConfig(); refreshDoctor(); refreshReady(); }
          });
        });
      });
    }

    var pick = document.getElementById('stPickDir');
    if (pick && !pick.dataset.csk) {
      pick.dataset.csk = '1';
      pick.addEventListener('click', function () {
        var inp = document.getElementById('stGamePath');
        var v = ((inp && inp.value) || '').trim();
        if (!v) { toastMessage('先把游戏 bin 目录粘进去'); return; }
        postJson('/api/gamebin', { path: v }).then(function (d) {
          toastMessage(d && d.ok ? ('游戏目录已改成 ' + d.game_bin) : ('没改：' + ((d && d.error) || '未知')));
          if (d && d.ok) { loadPluginConfig(); refreshDoctor(); refreshReady(); }
        });
      });
    }

    // 旧配置 / 旧数据的一次性迁移（按钮现在在「插件文件」卡底部，有东西时才出现）
    var mig = document.getElementById('stMigrate');
    if (mig && !mig.dataset.csk) {
      mig.dataset.csk = '1';
      mig.addEventListener('click', function () {
        var d = READY_ST.doctor || {};
        if (!window.confirm('把改名前的旧配置搬到新目录吗？\n\n' + (d.legacy_state || '') + '\n→ ' + (d.data_dir || '') +
                            '\n\n里面有游戏路径记忆和登录凭据。搬完旧目录就不存在了。')) return;
        postJson('/api/state/migrate', {}).then(function (r) {
          toastMessage(r && r.ok ? '已迁移旧配置' : ('没搬：' + ((r && r.error) || '未知')));
          refreshDoctor();
        });
      });
    }
    var mv = document.getElementById('stDataMigrate');
    if (mv && !mv.dataset.csk) {
      mv.dataset.csk = '1';
      mv.addEventListener('click', function () {
        var d = READY_ST.doctor || {};
        if (!window.confirm('把插件数据从游戏目录搬到启动器？\n\n' + (d.data_dir || '') + '\n→ ' + '（启动器 data 目录）' +
                            '\n\n会往游戏目录的 ini 里写一行 data_dir；日志、缓存、凭据、点歌队列随之搬走，只复制不删原件。')) return;
        postJson('/api/data/migrate', {}).then(function (r) {
          toastMessage(r && r.ok ? ('已搬：' + (r.result || '')) : ('没搬：' + ((r && r.error) || '未知')));
          refreshDoctor();
          refreshReady();
        });
      });
    }

    tbReadyEl();    // 先把标题栏那颗灯画出来，数据回来再校正
    // 错开首屏：doctor 内部要拉 /diag（1.2s 超时），和窗口第一次渲在一起会拖慢首帧
    setTimeout(refreshDoctor, 1500);
    // doctor 会问插件的 /diag（1.2s 超时），没必要 15 秒一次；30 秒够用了
    setInterval(refreshDoctor, 30000);
    setTimeout(refreshReady, 1600);
    setInterval(refreshReady, 15000);
  }

  /* ---------------- 必要配置：标题栏指示灯 + 展开面板 ----------------
     只回答「现在能不能正常跑」：游戏目录 / 插件文件 / ASI loader / 插件在跑 / 曲库。
     断在哪一项，面板里那一行本身就是入口（点了跳到能修它的页面）。
     详细状态都在「游戏设置」页按 ①..⑦ 的配置顺序分卡片摆着，这里只做提醒。
     额外功能（计分板 / 弹幕 / 点歌 / 小人）留在右下那张卡，和这边不混。 */
  var READY_ST = { doctor: null, status: null, plan: null, settings: null };

  function readyItems() {
    var d = READY_ST.doctor || {};
    var hints = d.loader_hints || [];
    var unknown = !READY_ST.doctor;      // 首帧还没拿到 doctor：先都算就绪，别闪一片红
    var plan = READY_ST.plan || {};
    var files = plan.files || [];
    var db = null;
    for (var i = 0; i < files.length; ++i) if (files[i].name === 'music_db.tsv') db = files[i];
    // 只认目标文件在不在：action=skip 既可能是"已经在"，也可能是"源头和目标都没有"，
    // 拿 action 判就绪会出现"曲库绿着但其实没有 music_db.tsv"的假绿灯。
    var dbOk = db ? (db.exists === true) : (typeof d.music_db === 'boolean' ? d.music_db : null);

    return [
      { id: 'game', label: '游戏目录', ok: unknown || hints.indexOf('chusanApp.exe') >= 0,
        fix: '去「游戏设置 · ① 游戏目录」选到 chusanApp.exe 所在目录', page: 1 },
      { id: 'asi', label: '插件文件', ok: unknown || !!d.asi,
        fix: '去「插件设置 · 插件文件」点「安装 · 更新插件」', page: 6 },
      { id: 'loader', label: 'ASI loader', ok: unknown || !!d.loader,
        fix: '去「插件设置 · 插件文件」看是哪一行不对，缺 loader 就装一个', page: 6 },
      { id: 'db', label: '曲库', ok: unknown || dbOk === true,
        fix: '去「插件设置 · 数据与曲库」点「重新检查」', page: 6 }
    ];
  }

  /* 标题栏那颗灯：全绿打勾、有未就绪显示红底数字；点开是一张卡片，流程图就画在卡片里 */
  function tbReadyEl() {
    var right = document.querySelector('.titlebar .tb-right');
    if (!right) return null;
    var pill = document.getElementById('tbReady');
    if (!pill) {
      pill = document.createElement('div');
      pill.className = 'tb-ready';
      pill.id = 'tbReady';
      pill.textContent = '\u00b7';
      right.insertBefore(pill, right.firstChild);
      pill.addEventListener('click', function (e) {
        e.stopPropagation();
        var panel = document.getElementById('readyPanel');
        if (panel) { panel.hidden = !panel.hidden; paintReadyPanel(); return; }
        buildReadyPanel();
      });
    }
    return pill;
  }

  function buildReadyPanel() {
    var panel = document.createElement('div');
    panel.className = 'csk-rp';
    panel.id = 'readyPanel';
    document.body.appendChild(panel);
    paintReadyPanel();
    setTimeout(function () {
      document.addEventListener('click', closeReadyPanel, { once: true });
    }, 0);
    document.addEventListener('keydown', function esc(e) {
      if (e.key === 'Escape') { closeReadyPanel(); document.removeEventListener('keydown', esc); }
    });
  }

  function closeReadyPanel() {
    var panel = document.getElementById('readyPanel');
    if (panel) panel.hidden = true;
  }

  function paintReadyPanel() {
    var items = readyItems();
    var bad = items.filter(function (it) { return !it.ok; });
    var tb = document.getElementById('tbReady');
    if (tb) {
      tb.className = 'tb-ready' + (bad.length ? ' bad' : ' ok');
      tb.textContent = bad.length ? String(bad.length) : '\u2713';   // 红底数字 = 几项没就绪
      tb.title = bad.length ? (bad.length + ' 项必要配置没就绪，点开看') : '必要配置全部就绪';
    }
    var panel = document.getElementById('readyPanel');
    if (!panel) return;
    // 卡片里画一条流程：游戏目录 —— 插件文件 —— 曲库（插件文件含 asi 与 loader）
    var byId = {};
    items.forEach(function (it) { byId[it.id] = it; });
    var steps = [
      { icon: '\u25A3', label: '游戏目录', ids: ['game'], anchor: 'stGamePath', page: 1 },
      { icon: '\u2699', label: '插件文件', ids: ['asi', 'loader'], anchor: 'stInstall', page: 6 },
      { icon: '\u266B', label: '曲库', ids: ['db'], anchor: 'dcSong', page: 6 }
    ];
    var hasDir = !!(READY_ST.doctor && READY_ST.doctor.game_bin);
    steps.forEach(function (s2) {
      s2.ok = s2.ids.every(function (id) { return !byId[id] || byId[id].ok; });
      if (!hasDir) s2.ok = false;   // 曲库/插件文件都依赖游戏目录
    });
    var html = '<div class="rc-diag">';
    steps.forEach(function (s2, i) {
      if (i) html += '<span class="rc-link' + (steps[i - 1].ok && s2.ok ? '' : ' off') + '"></span>';
      html += '<div class="rc-node' + (s2.ok ? '' : ' off') + '" data-anchor="' + s2.anchor + '">' +
              '<span class="rc-ic">' + s2.icon + '</span>' +
              '<span class="rc-lb">' + esc(s2.label) + '</span></div>';
    });
    html += '</div>';
    var broken = steps.filter(function (s2) { return !s2.ok; });
    html += '<div class="rc-body"><div class="rc-t">' +
            (broken.length ? (esc(broken[0].label) + ' 还没配好') : '配置就绪') + '</div>' +
            '<div class="rc-d">' + (broken.length
              ? esc(broken.map(function (s2) { return s2.label; }).join('、') + ' 需要处理，点方块或下面的按钮')
              : '游戏目录、插件文件与曲库都已就位，直接启动游戏即可') +
            '</div></div>';
    html += '<button class="rc-btn" type="button">' + (broken.length ? '去处理' : '打开游戏设置') + '</button>';
    panel.innerHTML = html;

    [].slice.call(panel.querySelectorAll('.rc-node')).forEach(function (el) {
      el.addEventListener('click', function () {
        closeReadyPanel();
        var step = steps.filter(function (s3) { return s3.anchor === el.getAttribute('data-anchor'); })[0];
        if (typeof window.gotoPage === 'function') window.gotoPage(step && step.page ? step.page : 1);
        var t = document.getElementById(el.getAttribute('data-anchor'));
        var c = t && t.closest ? t.closest('.card') : null;
        if (c && c.scrollIntoView) setTimeout(function () {
          c.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }, 120);
      });
    });
    var goBtn = panel.querySelector('.rc-btn');
    if (goBtn) goBtn.addEventListener('click', function () {
      closeReadyPanel();
      if (typeof window.gotoPage === 'function')
        window.gotoPage(broken.length && broken[0].page ? broken[0].page : 1);
    });
  }


  /* ---------------- 游戏设置页：按配置顺序填四张卡 ----------------
     ① 游戏目录 ② 插件文件 ③ 数据目录 ④ 曲库与别名（⑤⑥⑦ 是 Segatools / 显示 / 补丁） */
  /// 设置页统一的一行清单：标签 / 值 / 对错标记（ok 传 null = 未知，不画标记）
  function kv(ok, label, value) {
    var mark = ok === null ? '' : (ok ? '\u2713' : '!');
    var cls = ok === null ? '' : (ok ? ' ok' : ' bad');
    return '<div class="kv' + cls + '"><span class="k">' + esc(label) + '</span>' +
           '<span class="v">' + esc(value == null ? '' : value) + '</span>' +
           '<span class="mark">' + mark + '</span></div>';
  }

  /* 设置页只认 /api/settings 一个来源。
     这里把它翻成页面原来吃的形状（d / plan / st），下面的绘制逻辑一个字没动 ——
     换的是数据来源，不是画法。S1 之后再把形状本身也拉直。 */
  function settingsView(S) {
    var pl = S.plugin || {}, paths = S.paths || {};
    var byName = {}, byDir = {};
    (S.files || []).forEach(function (f) { byName[f.name] = f; });
    (S.dirs || []).forEach(function (x) { byDir[x.name] = x; });
    var db = byName['music_db.tsv'] || {};
    var al = byName['music_alias.tsv'] || {};
    var best = byName['best.json'] || {};
    var web = byDir.web || {};
    return {
      doctor: {
        game_bin: paths.game_bin || '',
        loader_hints: pl.loader_hints || [],
        installed: pl.ledger || null,
        update_available: pl.update_available === true,
        asi: pl.asi === true,
        loader: pl.loader === true,
        data_dir: paths.data || '',
        legacy_state: S.legacy_state || null,
        data_in_game_dir: paths.data_in_game_dir === true,
        music_db: db.exists === true,
        music_db_path: db.path || '',
        music_alias: al.exists === true
      },
      plan: { files: S.files || [] },
      st: { best_mtime: best.mtime || 0, web_files: web.count || 0 }
    };
  }

  /* ---------------- 插件数据：三组 ----------------
     数据全来自 /api/settings 的 files[]/dirs[]，不再单独请求。
     这一版只读：告诉用户"这些文件是什么、多大、什么时候动过"。
     清空/重新导入这类按钮，下一步逐个加（每个都要确认卡）。 */
  function fmtBytes(n) {
    n = n | 0;
    if (n < 1024) return n + ' B';
    if (n < 1024 * 1024) return (n / 1024).toFixed(n < 10240 ? 1 : 0) + ' KB';
    return (n / 1024 / 1024).toFixed(1) + ' MB';
  }

  // 打开位置一律给"文件夹"：传文件路径的话资源管理器会选中那个文件，用户会觉得"我让你开目录你给我开文件"。
  function dirOf(p) {
    p = String(p || '');
    var i = p.lastIndexOf('\\');
    if (i < 0) i = p.lastIndexOf('/');
    return i > 0 ? p.slice(0, i) : p;
  }

  function fmtTime(ms) {
    if (!ms) return '';
    try { return new Date(ms).toLocaleString(); } catch (e) { return ''; }
  }

  function ensureDataCards() {
    var sec = document.getElementById('pg-plugin');
    if (!sec) return null;
    var box = document.getElementById('dataCards');
    if (box) return box;
    box = document.createElement('div');
    box.id = 'dataCards';
    box.innerHTML =
      '<div class="card"><div class="card-h">歌曲信息</div><div id="dcSong"></div>' +
        '<div class="hint" id="dcWhere"></div></div>' +
      '<div class="card"><div class="card-h">个人成绩</div><div id="dcScore"></div></div>' +
      '<div class="card"><div class="card-h">直播与点歌</div><div id="dcLive"></div>' +
        '<div class="hint">凭据只显示"有没有"，不显示内容；清空类操作要确认。</div></div>';
    // 放在「参数」后面：先看配置，再看数据
    var anchor = document.getElementById('cardParams') || document.getElementById('profCard');
    if (anchor && anchor.parentNode === sec) sec.insertBefore(box, anchor.nextSibling);
    else sec.insertBefore(box, sec.firstChild);
    return box;
  }

  /* 卡片上的按钮：点了干什么由这张表决定，不把路径直接写进 HTML 属性。 */
  var DATA_ACTIONS = [];

  function dataAct(label, act) {
    DATA_ACTIONS.push(act);
    return '<button class="sm ghost" data-dact="' + (DATA_ACTIONS.length - 1) + '">' + esc(label) + '</button>';
  }

  /// 同样走 DATA_ACTIONS，但渲染成不抢视线的小字链接（实验性入口用）
  function dataLink(label, act) {
    DATA_ACTIONS.push(act);
    return '<a class="sf-link" data-dact="' + (DATA_ACTIONS.length - 1) + '">' + esc(label) + '</a>';
  }

  function wireDataActions() {
    var box = document.getElementById('dataCards');
    if (!box || box.getAttribute('data-wired')) return;
    box.setAttribute('data-wired', '1');
    box.addEventListener('click', function (e) {
      var b = e.target && e.target.closest ? e.target.closest('[data-dact]') : null;
      if (!b) return;
      var act = DATA_ACTIONS[+b.getAttribute('data-dact')];
      if (!act) return;
      if (act.open) {
        postJson('/api/open', { path: act.open }).then(function (d) {
          toastMessage(d && d.ok ? '已打开' : ((d && d.error) || '打不开这个位置'));
        });
        return;
      }
      if (act.aliasSync) {
        var btn = b;
        var old = btn.textContent;
        btn.disabled = true; btn.textContent = '更新中…';
        postJson('/api/alias/sync', {}).then(function (d) {
          btn.disabled = false; btn.textContent = old;
          if (d && d.ok) {
            toastMessage('别名 +' + (d.added | 0) + ' 条（共 ' + (d.total | 0) + ' 条在线，重启游戏后生效）');
            if (typeof paintDataCards === 'function') paintDataCards();
          } else {
            toastMessage((d && d.error) || '更新失败 · 看日志');
          }
        }).catch(function () {
          btn.disabled = false; btn.textContent = old;
          toastMessage('更新失败 · 网络或代理问题');
        });
        return;
      }
      if (act.search) {
        openSongBrowser();
        return;
      }
      if (act.reset) {
        resetData(act.reset);
        return;
      }
      if (act.cacheLimit) {
        openCacheLimit();
        return;
      }
      if (act.purge) {
        purgeData(act.purge);
        return;
      }
      if (act.scoreFetch) {
        openScoreFetch();
        return;
      }
      if (act.importBest) {
        openBestImport();
        return;
      }
      if (act.mergeLocal) {
        // 把本机打出的新高分并回 best.json（叠层本来就取三方最大值，这里是为了推分表）
        toastMessage('正在合并本机记录…');
        postJson('/api/best/merge-local', {}).then(function (d) {
          if (!d || !d.ok) { toastMessage('合并失败：' + ((d && d.error) || '没有响应')); return; }
          toastMessage('已合并 · 抬高 ' + (d.raised | 0) + ' 条，未变 ' + (d.same | 0) +
                       ' 条，未收录 ' + (d.missing | 0) + ' 条');
          refreshDoctor();
          try { if (typeof paintDataCards === 'function') paintDataCards(); } catch (e) {}
        });
        return;
      }
      if (act.sync) {
        cskConfirm({
          title: '从游戏目录重建曲库',
          okLabel: '开始同步',
          sections: [
            { t: '会做什么',
              html: '读游戏目录里每首歌的 <code>Music.xml</code>，解析成一份 <code>music_db.tsv</code>。' },
            { t: '会碰什么',
              html: '游戏目录<b>只读</b>，不写任何游戏文件。结果写进启动器自己的数据目录；' +
                    '如果那里已经有一份，会先留成 <code>.bak-时间戳</code> 再覆盖。' },
            { t: '什么时候用',
              html: '游戏更新过、或者曲库显示「未载入」时。平时不用点。' }
          ]
        }).then(function (go) {
          if (!go) return;
          toastMessage('正在解析游戏里的 Music.xml…');
          postJson('/api/songdb/sync', { confirm: true }).then(function (d) {
            if (d && d.ok) {
              toastMessage('曲库已重建：' + d.songs + ' 首（读了 ' + d.files + ' 个文件）');
              refreshReady();
            } else {
              toastMessage('同步失败：' + ((d && d.error) || '没有响应'));
            }
          });
        });
      }
    });
  }

  var SONG_DIFF_SHORT = ['B', 'A', 'E', 'M', 'U', 'WE'];
  var _sbTimer = 0;

  // 与后端同一条规则：定数小数 .6~.9 才带「+」
  function lvLabel(v) {
    if (!v || v <= 0) return '';
    var i = Math.floor(v);
    return (v - i >= 0.6 - 1e-9 ? i + '+' : String(i));
  }

  /* 歌曲库弹窗：搜索 + 版本 / 分类 / 等级筛选 + 排序。
     功能性操作一律走弹窗（卡片里只留一行状态）。 */
  /* 封面缓存上限：0 = 不自动清。改了立刻按新上限检查一次。 */
  /* ================= Segatools 配置与预设 =================
     一个预设 = 保存那一刻整份 segatools.ini 的快照。四件事分开做，别混成一个按钮：
       · 编辑预设   改启动器里存的那份，不碰游戏目录
       · 应用到游戏 把预设写回 segatools.ini（写前先给差异 + .bak）
       · 切换       换一个预设（只改"当前是谁"，不写文件）
       · 采集       用当前 ini 覆盖预设
     卡片里只留一行摘要，全部操作在弹窗里。 */
  var SGM = null;     // 弹窗状态；null = 没打开

  function sgClone(o) { return JSON.parse(JSON.stringify(o || {})); }

  function sgFlat(sections) {
    var out = {};
    Object.keys(sections || {}).forEach(function (s) {
      var keys = sections[s] || {};
      Object.keys(keys).forEach(function (k) { out[s + '.' + k] = String(keys[k] == null ? '' : keys[k]); });
    });
    return out;
  }

  function sgSame(a, b) { return JSON.stringify(a || {}) === JSON.stringify(b || {}); }

  function sgDiffCount(sections, fileVals) {
    var flat = sgFlat(sections), n = 0;
    Object.keys(flat).forEach(function (k) {
      if (String(fileVals[k] == null ? '' : fileVals[k]) !== flat[k]) n++;
    });
    return n;
  }

  function ensureSegatoolsSlim() {
    var card = document.getElementById('cardSegatools');
    if (!card || card.getAttribute('data-slim')) return;
    card.setAttribute('data-slim', '1');
    // 设计稿原来的内联编辑器整体挪走（永不显示）
    var holder = document.createElement('div');
    holder.id = 'sgBodyHolder';
    holder.style.display = 'none';
    var kids = [];
    for (var i = 0; i < card.children.length; i++) {
      var ch = card.children[i];
      if (ch.classList && ch.classList.contains('card-h')) continue;
      kids.push(ch);
    }
    kids.forEach(function (ch) { holder.appendChild(ch); });
    document.body.appendChild(holder);

    var sum = document.createElement('div');
    sum.className = 'csk-dm-sum';
    sum.innerHTML =
      '<span class="k">配置</span><span class="v" id="sgSumV">segatools.ini</span>' +
      '<span class="grow"></span><button class="sm ghost" id="sgOpenBtn">打开设置</button>';
    card.appendChild(sum);
    var sgPath = document.createElement('div');
    sgPath.className = 'filepath';
    sgPath.id = 'sgPathV';
    sgPath.textContent = '来源：segatools.ini';
    card.appendChild(sgPath);
    var btn = sum.querySelector('#sgOpenBtn');
    if (btn) btn.addEventListener('click', openSegatoolsModal);
    paintSegatoolsSummary();
  }

  function paintSegatoolsSummary() {
    var v = document.getElementById('sgSumV');
    if (!v) return;
    Promise.all([getJson('/api/segatools'), getJson('/api/segatools/presets')]).then(function (r) {
      var d = r[0], p = r[1];
      if (!d || !d.ok) { v.textContent = '没找到 segatools.ini'; stCls(v, 'st-bad'); return; }
      var n = (d.sections || []).length;
      var items = (p && p.items) || [];
      var cur = (p && (p.active || p.matched)) || '';
      v.textContent = 'segatools.ini · ' + n + ' 段 · ' +
        (cur ? ('预设：' + cur)
             : (items.length ? ('没有和 ini 一致的预设（存了 ' + items.length + ' 个）') : '无预设'));
      stCls(v, cur ? 'st-ok' : (items.length ? 'st-warn' : 'st-dim'));
      var pv = document.getElementById('sgPathV');
      if (pv && d.path) pv.textContent = '来源：' + d.path;
    }).catch(function () { v.textContent = '读取失败'; stCls(v, 'st-bad'); });
  }

  /* 弹窗：左边预设 + 右边内容。所有动作都走这里，卡片里不再放第二套逻辑。 */
  window.cskSegaOpen = function () { openSegatoolsModal(); };   // 自检/--js 用
  function openSegatoolsModal() {
    var old = document.getElementById('cskSgDlg');
    if (old && old.parentNode) old.parentNode.removeChild(old);

    var wrap = document.createElement('div');
    wrap.id = 'cskSgDlg';
    wrap.className = 'csk-consent';
    wrap.innerHTML =
      '<div class="cc-card sg-card" role="dialog" aria-modal="true">' +
        '<div class="cc-h"><span>Segatools 配置</span><span class="sgm-file" id="sgmFile"></span>' +
        '<button class="sgm-x" data-sgm="close" title="关闭">×</button></div>' +
        '<div class="sgm-body">' +
          '<div class="sgm-rail">' +
            '<div class="sgm-rail-h"><span>预设</span>' +
              '<button class="sm ghost sgm-new" data-sgm="new">新建</button></div>' +
            '<div class="sgm-list" id="sgmList"></div>' +
            '<div class="sgm-rail-act" id="sgmRailAct"></div>' +
            '<div class="sgm-ini" id="sgmIniRow" data-sgsel="">' +
              '<span class="n">不使用预设</span><span class="d">直接改 segatools.ini</span></div>' +
            '<div class="sgm-form" id="sgmForm"></div>' +
          '</div>' +
          '<div class="sgm-main">' +
            '<div class="sgm-head" id="sgmHead"></div>' +
            '<div class="sgm-tabs" id="sgmTabs"></div>' +
            '<div class="sgm-fields" id="sgmFields"></div>' +
            '<div class="sgm-actions" id="sgmActions"></div>' +
          '</div>' +
        '</div>' +
        '<div class="sgm-log" id="sgmLog">就绪</div>' +
      '</div>';
    document.body.appendChild(wrap);

    var st = SGM = {
      ini: null, fileVals: {}, list: [], active: '',
      name: '', saved: null, draft: null, mode: 'preset',
      sec: '', dirty: false, log: []
    };
    function D(id) { return document.getElementById(id); }

    // Esc = 关闭（有未保存改动时仍会拦一次）
    function onKey(e) { if (e.key === 'Escape') { e.preventDefault(); closeDlg(); } }
    document.addEventListener('keydown', onKey, true);

    function log(msg) {
      var t = new Date();
      var hh = ('0' + t.getHours()).slice(-2), mm = ('0' + t.getMinutes()).slice(-2);
      st.log.push(hh + ':' + mm + ' ' + msg);
      if (st.log.length > 40) st.log.shift();
      var el = D('sgmLog');
      if (el) { el.textContent = st.log.join('   ·   '); el.scrollLeft = el.scrollWidth; }
    }

    /* ---------------- 数据 ---------------- */

    function loadIni() {
      return getJson('/api/segatools').then(function (d) {
        if (d && d.ok) {
          st.ini = d;
          st.fileVals = {};
          (d.sections || []).forEach(function (s) {
            (s.keys || []).forEach(function (k) {
              st.fileVals[s.name + '.' + k.key] = String(k.value == null ? '' : k.value);
            });
          });
          var f = D('sgmFile');
          if (f) f.textContent = d.path || '';
          return true;
        }
        st.ini = null; st.fileVals = {};
        var f2 = D('sgmFile');
        if (f2) f2.textContent = (d && (d.hint || d.error)) || '读不到 segatools.ini';
        return false;
      }).catch(function () {
        var f3 = D('sgmFile');
        if (f3) f3.textContent = '启动器没响应';
        return false;
      });
    }

    function iniSections() {
      var out = {};
      ((st.ini && st.ini.sections) || []).forEach(function (s) {
        var keys = {};
        (s.keys || []).forEach(function (k) { keys[k.key] = String(k.value == null ? '' : k.value); });
        out[s.name] = keys;
      });
      return out;
    }

    function loadList() {
      return getJson('/api/segatools/presets').then(function (p) {
        st.list = (p && p.items) || [];
        st.active = (p && p.active) || '';
        renderRail();
      }).catch(function () {
        st.list = []; st.active = '';
        renderRail();
      });
    }

    /* ---------------- 选中 ---------------- */

    function select(name, quiet) {
      if (!name) { iniMode(quiet); return; }
      if (!quiet && st.dirty) {
        cskConfirm({
          title: '切到「' + name + '」？',
          okLabel: '丢掉改动',
          cancelLabel: '先不动',
          sections: [{ t: '「' + st.name + '」有没保存的改动',
                       html: '切走之后这些改动就没了；segatools.ini 本身不受影响。' }]
        }).then(function (go) { if (go) doSelect(name); });
        return;
      }
      doSelect(name);
    }

    function doSelect(name) {
      getJson('/api/segatools/presets?name=' + encodeURIComponent(name)).then(function (d) {
        if (!d || !d.ok) { toastMessage((d && d.error) || '读不到这个预设'); return; }
        st.name = name; st.mode = 'preset';
        st.saved = d.sections || {};
        st.draft = sgClone(st.saved);
        st.dirty = false;
        var secs = Object.keys(st.draft);
        st.sec = secs.indexOf(st.sec) >= 0 ? st.sec : (secs[0] || '');
        renderAll();
        var n = (d.diff && (d.diff.changed + d.diff.added)) || 0;
        log('选中「' + name + '」' + (n ? ('· 与游戏文件差 ' + n + ' 项') : '· 与游戏文件一致'));
      }).catch(function () { toastMessage('读取预设失败'); });
    }

    function iniMode(quiet) {
      if (!quiet && st.dirty) {
        cskConfirm({
          title: '切到「直接改 ini」？',
          okLabel: '丢掉改动',
          cancelLabel: '先不动',
          sections: [{ t: '有没保存的改动', html: '切走之后这些改动就没了；已经写进 ini 的部分照旧。' }]
        }).then(function (go) { if (go) doIniMode(); });
        return;
      }
      doIniMode();
    }

    function doIniMode() {
      st.mode = 'ini'; st.name = '';
      st.draft = iniSections();
      st.saved = sgClone(st.draft);
      st.dirty = false;
      var secs = Object.keys(st.draft);
      st.sec = secs.indexOf(st.sec) >= 0 ? st.sec : (secs[0] || '');
      renderAll();
      log('直接编辑 segatools.ini（不经过预设）');
    }

    /* ---------------- 渲染 ---------------- */

    function renderAll() { renderRail(); renderRailAct(); renderHead(); renderTabs(); renderFields(); renderActions(); }

    function renderRail() {
      var box = D('sgmList');
      if (!box) return;
      var rows = st.list.map(function (it) {
        var on = (st.mode === 'preset' && it.name === st.name);
        return '<div class="sgm-item' + (on ? ' on' : '') + '" data-sgsel="' + esc(it.name) + '">' +
          '<div class="n">' + esc(it.name) +
            (it.active ? '<span class="sgm-badge act">已应用</span>' : '') + '</div>' +
          '<div class="d">' + it.sections + ' 段 · ' + it.keys + ' 项' +
            (it.updated_at ? (' · ' + esc(String(it.updated_at).slice(5, 16))) : '') + '</div>' +
        '</div>';
      }).join('');
      if (!st.list.length) rows = '<div class="sgm-empty">还没有预设。点「新建」把当前的 segatools.ini 存一份。</div>';
      box.innerHTML = rows;
      var ini = D('sgmIniRow');
      if (ini) ini.classList.toggle('on', st.mode === 'ini');
    }

    /* 左栏只放预设自己的事：保存 / 改名 / 复制 / 删除。
       采集当前 ini = 新建同名（会问覆盖）；还原 ini = 在「不使用预设」里。
       右边只留一件正经事：把当前内容应用到 segatools.ini。 */
    function renderRailAct() {
      var el = D('sgmRailAct');
      if (!el) return;
      if (st.mode === 'ini' || !st.name) {
        el.innerHTML = '<div class="sgm-tip">' +
          (st.mode === 'ini'
            ? '这是直接改 ini 的模式。改完点右下「应用」，写前留 .bak。'
            : '选一个预设后，这里出现保存 / 改名 / 复制 / 删除。') +
          '</div>';
        return;
      }
      el.innerHTML =
        '<button class="sgm-save' + (st.dirty ? ' dirty' : '') + '" data-sgm="save">' +
          (st.dirty ? '保存修改（未保存）' : '保存修改') + '</button>' +
        '<div class="sgm-grid">' +
          '<button class="sm ghost" data-sgm="rename">重命名</button>' +
          '<button class="sm ghost" data-sgm="dupe">复制</button>' +
          '<button class="sm ghost danger" data-sgm="del">删除</button>' +
        '</div>';
    }

    function renderHead() {
      var el = D('sgmHead');
      if (!el) return;
      if (st.mode === 'ini') {
        el.innerHTML = '<div class="t">直接编辑 segatools.ini</div>' +
          '<div class="s">改完点右下角「应用」才写文件，写前留 .bak；注释和顺序保留。</div>';
        return;
      }
      if (!st.name) {
        el.innerHTML = '<div class="t">先选一个预设</div><div class="s">左边点一个，或者「新建」把当前 ini 存成预设。</div>';
        return;
      }
      var n = sgDiffCount(st.draft, st.fileVals);
      el.innerHTML =
        '<div class="t">' + esc(st.name) +
          (st.dirty ? '<span class="sgm-badge dirty">未保存</span>' : '') +
          (n === 0 ? '<span class="sgm-badge act">已是 ini 当前</span>' : '') +
        '</div>' +
        '<div class="s">' + (n ? (n + ' 项和 ini 不一样') : '和 ini 完全一致') + '</div>';
    }

    function sectionChanged(name) {
      var sec = (st.draft || {})[name] || {};
      return Object.keys(sec).some(function (k) {
        var fv = st.fileVals[name + '.' + k];
        return String(fv == null ? '' : fv) !== String(sec[k] == null ? '' : sec[k]);
      });
    }

    function renderTabs() {
      var el = D('sgmTabs');
      if (!el) return;
      var secs = Object.keys(st.draft || {});
      if (st.sec && secs.indexOf(st.sec) < 0) st.sec = secs[0] || '';
      var extra = [];
      if (st.mode === 'preset') {
        extra = Object.keys(iniSections()).filter(function (n) { return secs.indexOf(n) < 0; });
      }
      el.innerHTML = secs.map(function (n) {
        return '<span class="sgm-tab' + (n === st.sec ? ' on' : '') +
          (sectionChanged(n) ? ' chg' : '') + '" data-sgsec="' + esc(n) + '">' + esc(n || '(无段名)') + '</span>';
      }).join('') + extra.map(function (n) {
        return '<span class="sgm-tab off" title="游戏文件里有这一段，预设里没有；应用预设不会删掉它">' + esc(n) + '</span>';
      }).join('');
    }

    function renderFields() {
      var el = D('sgmFields');
      if (!el) return;
      var sec = ((st.draft || {})[st.sec]) || {};
      var keys = Object.keys(sec);
      if (!keys.length) {
        el.innerHTML = '<div class="sgm-empty">' +
          (st.mode === 'ini' ? '没有可编辑的段' : '这个预设有问题：没有键') + '</div>';
        return;
      }
      el.innerHTML =
        '<div class="sgm-sech">' + esc(st.sec || '(无段名)') +
          '<span class="d">' + keys.length + ' 项 · 黄底 = 和游戏文件不一样</span></div>' +
        keys.map(function (k) {
          var full = st.sec + '.' + k;
          var v = String(sec[k] == null ? '' : sec[k]);
          var fv = st.fileVals[full];
          var diff = String(fv == null ? '' : fv) !== v;
          return '<label class="sgm-row' + (diff ? ' diff' : '') + '">' +
            '<span class="k" title="' + esc(full) + '">' + esc(k) + '</span>' +
            '<input class="sb-in" data-k="' + esc(k) + '" value="' + esc(v) + '" spellcheck="false">' +
          '</label>';
        }).join('');
    }

    function renderActions() {
      var el = D('sgmActions');
      if (!el) return;
      if (st.mode === 'ini') {
        el.innerHTML =
          '<button class="sgm-link" data-sgm="restore">用 .bak 还原</button>' +
          '<span class="sgm-hint">' + (st.dirty ? '有未写入的改动' : '和文件一致') + '</span>' +
          '<span class="grow"></span>' +
          '<button class="sgm-apply" data-sgm="writeini">应用</button>';
        return;
      }
      if (!st.name) {
        el.innerHTML = '<span class="sgm-hint">选一个预设后，右下角出现「应用」</span>';
        return;
      }
      var n = sgDiffCount(st.draft, st.fileVals);
      el.innerHTML =
        '<span class="sgm-hint">' + (n ? (n + ' 项会写进 segatools.ini') : '和 ini 一致，应用不会改动文件') + '</span>' +
        '<span class="grow"></span>' +
        '<button class="sgm-apply" data-sgm="apply">应用</button>';
    }

    /* ---------------- 小表单 ---------------- */

    function hideForm() {
      var f = D('sgmForm');
      if (f) f.innerHTML = '';
    }

    function showForm(title, value, okLabel, onOk) {
      var f = D('sgmForm');
      if (!f) return;
      f.innerHTML =
        '<div class="sgm-form-h">' + esc(title) + '</div>' +
        '<input class="sb-in" id="sgmFormIn" value="' + esc(value || '') + '" placeholder="预设名（1~24 字）" spellcheck="false">' +
        '<div class="row">' +
          '<button class="sm pri" data-sgf="ok">' + esc(okLabel) + '</button>' +
          '<button class="sm ghost" data-sgf="no">取消</button>' +
        '</div>';
      var inp = f.querySelector('#sgmFormIn');
      var go = function () {
        var v = (inp.value || '').trim();
        if (!v) { toastMessage('先起个名字'); inp.focus(); return; }
        hideForm();
        onOk(v);
      };
      f.querySelector('[data-sgf="ok"]').onclick = go;
      f.querySelector('[data-sgf="no"]').onclick = hideForm;
      inp.onkeydown = function (ev) { if (ev.key === 'Enter') go(); };
      setTimeout(function () { inp.focus(); inp.select(); }, 30);
    }

    /* ---------------- 动作 ---------------- */

    function createPreset(name) {
      postJson('/api/segatools/presets', { action: 'create', name: name }).then(function (r) {
        if (r && r.ok) {
          log('已新建预设「' + name + '」（' + r.keys + ' 项）');
          toastMessage('已保存为「' + name + '」');
          loadList().then(function () { select(name, true); paintSegatoolsSummary(); });
          return;
        }
        if (r && r.needs_overwrite === 'undefined') { /* noop */ }
        if (r && /已存在/.test(r.error || '')) {
          cskConfirm({
            title: '「' + name + '」已经有了',
            okLabel: '用当前 ini 覆盖',
            cancelLabel: '换个名字',
            sections: [{ t: '会丢什么',
                         html: '这个预设原来存的内容会被现在 <code>segatools.ini</code> 的内容整份替换掉。' }]
          }).then(function (go) {
            if (!go) return;
            postJson('/api/segatools/presets', { action: 'create', name: name, overwrite: true }).then(function (r2) {
              if (r2 && r2.ok) {
                log('已覆盖预设「' + name + '」');
                toastMessage('已覆盖「' + name + '」');
                loadList().then(function () { select(name, true); paintSegatoolsSummary(); });
              } else toastMessage((r2 && r2.error) || '覆盖失败');
            });
          });
          return;
        }
        if (!(r && /已存在/.test(r.error || ''))) toastMessage((r && r.error) || '新建失败');
      });
    }

    function savePreset() {
      postJson('/api/segatools/presets', { action: 'update', name: st.name, sections: st.draft }).then(function (r) {
        if (r && r.ok) {
          st.saved = sgClone(st.draft); st.dirty = false;
          renderHead(); renderTabs(); renderActions(); renderRailAct();
          log('已保存预设「' + st.name + '」（' + r.keys + ' 项）');
          toastMessage('预设已保存');
          loadList();
        } else toastMessage((r && r.error) || '保存失败');
      });
    }

    function doApply() {
      postJson('/api/segatools/presets', { action: 'apply', name: st.name, sections: st.draft, confirm: true })
        .then(function (r) {
          if (!r || !r.ok) { toastMessage((r && r.error) || '应用失败', 'bad'); log('应用失败：' + ((r && r.error) || '')); return; }
          // 应用写的是 ini，不等于把草稿存进预设：预设里没保存的改动仍然算没保存
          st.dirty = st.mode === 'preset' ? !sgSame(st.draft, st.saved) : false;
          log('已应用到游戏：' + r.count + ' 项 → ' + r.file);
          toastMessage('已应用「' + st.name + '」· ' + r.count + ' 项 · 重启游戏后生效');
          loadIni().then(loadList).then(function () { renderAll(); paintSegatoolsSummary(); });
        });
    }

    /* 差异行：确认卡里直接列出「键 · 旧值 → 新值」，和弹窗里同一套视觉 */
    function diffRows(items, max) {
      var shown = items.slice(0, max).map(function (it) {
        return '<div class="dvrow"><code>' + esc(it.key) + '</code>' +
          '<span class="from">' + esc(it.from === '' ? '(空)' : it.from) + '</span>' +
          '<span class="arrow">→</span>' +
          '<span class="to">' + esc(it.to === '' ? '(空)' : it.to) + '</span></div>';
      }).join('');
      if (items.length > max) shown += '<div class="dvmore">…还有 ' + (items.length - max) + ' 项</div>';
      return shown;
    }

    function askApply() {
      postJson('/api/segatools/presets', { action: 'apply', name: st.name, sections: st.draft }).then(function (r) {
        if (r && r.ok) { doApply(); return; }
        if (!r || !r.needs_confirm) { toastMessage((r && r.error) || '应用失败'); log('应用失败：' + ((r && r.error) || '')); return; }
        var d = r.diff || { items: [] };
        var items = d.items || [];
        if (!items.length) {
          log('和 ini 一致，没有要写的');
          toastMessage('和 ini 一致，没有要写的');
          return;
        }
        cskConfirm({
          title: '应用「' + st.name + '」到 segatools.ini',
          okLabel: '写入文件',
          cancelLabel: '先不动',
          sections: [
            { t: '会改写游戏目录里的文件', html: '<code>' + esc(r.file || '') + '</code>' },
            { t: '改动 ' + d.changed + ' 项 · 新增 ' + d.added + ' 项', html: diffRows(items, 12) },
            { t: '出问题怎么回去',
              html: '写之前原文件会备份到 <code>backups\\</code>，复制回去就是刚才的样子。' },
            { t: '什么时候生效', html: '重启游戏之后。游戏正在跑时改 ini 不会热生效。', box: true }
          ]
        }).then(function (go) { if (go) doApply(); });
      });
    }

    function writeIni() {
      var base = sgFlat(iniSections()), now = sgFlat(st.draft), changes = {}, n = 0;
      Object.keys(now).forEach(function (k) { if (base[k] !== now[k]) { changes[k] = now[k]; n++; } });
      if (!n) { toastMessage('没有改动'); return; }
      var doIt = function () {
        postJson('/api/segatools', { changes: changes, confirm: true }).then(function (r2) {
          if (!r2 || !r2.ok) { toastMessage((r2 && r2.error) || '写入失败'); return; }
          st.saved = sgClone(st.draft); st.dirty = false;
          log('已写入 segatools.ini：' + n + ' 项');
          toastMessage('已写入 ' + n + ' 项 · 重启游戏后生效');
          loadIni().then(function () { renderAll(); paintSegatoolsSummary(); });
        });
      };
      postJson('/api/segatools', { changes: changes }).then(function (r) {
        if (r && r.ok) { doIt(); return; }
        if (!r || !r.needs_confirm) { toastMessage((r && r.error) || '写入失败'); return; }
        var keys = Object.keys(changes);
        var rows = diffRows(keys.map(function (k) {
          return { key: k, from: st.fileVals[k] == null ? '' : st.fileVals[k], to: changes[k] };
        }), 12);
        cskConfirm({
          title: '写入 segatools.ini',
          okLabel: '写入文件',
          cancelLabel: '先不动',
          sections: [
            { t: '会改写游戏目录里的文件', html: '<code>' + esc(r.file || '') + '</code>' },
            { t: '改动 ' + n + ' 项', html: rows },
            { t: '出问题怎么回去',
              html: '写之前原文件会备份到 <code>backups\\</code>，复制回去就是刚才的样子。' }
          ]
        }).then(function (go) { if (go) doIt(); });
      });
    }

    wrap.addEventListener('click', function (e) {
      var t = e.target;
      if (!t || !t.closest) return;

      var item = t.closest('[data-sgsel]');
      if (item) { select(item.getAttribute('data-sgsel')); return; }

      var tab = t.closest('[data-sgsec]');
      if (tab) {
        st.sec = tab.getAttribute('data-sgsec');
        renderTabs(); renderFields();
        return;
      }

      var b = t.closest('[data-sgm]');
      if (!b) return;
      var act = b.getAttribute('data-sgm');

      if (act === 'close') { closeDlg(); return; }
      if (act === 'restore') { restore(); return; }
      if (act === 'new') { showForm('新建预设（采集当前 ini）', '', '保存为预设', createPreset); return; }
      if (act === 'save') { savePreset(); return; }
      if (act === 'apply') { askApply(); return; }
      if (act === 'writeini') { writeIni(); return; }
      if (act === 'rename') {
        showForm('重命名「' + st.name + '」', st.name, '改名', function (nn) {
          postJson('/api/segatools/presets', { action: 'rename', name: st.name, new: nn }).then(function (r) {
            if (r && r.ok) {
              st.name = nn; log('已改名：' + nn); toastMessage('已改名');
              loadList().then(function () { select(nn, true); paintSegatoolsSummary(); });
            } else toastMessage((r && r.error) || '改名失败');
          });
        });
        return;
      }
      if (act === 'dupe') {
        showForm('复制「' + st.name + '」为', st.name + ' 副本', '复制', function (nn) {
          postJson('/api/segatools/presets', { action: 'duplicate', name: st.name, new: nn }).then(function (r) {
            if (r && r.ok) { log('已复制为「' + nn + '」'); toastMessage('已复制'); loadList(); }
            else toastMessage((r && r.error) || '复制失败');
          });
        });
        return;
      }
      if (act === 'del') {
        var goneName = st.name;
        cskConfirm({
          title: '删除预设「' + goneName + '」',
          okLabel: '删除',
          cancelLabel: '留着',
          sections: [{ t: '只会删启动器里的预设', html: 'segatools.ini 和它的 .bak 都照旧，删了也能再「新建」采集回来。' }]
        }).then(function (go) { if (!go) return; doDeletePreset(goneName); });
        return;
      }
      if (act === 'noop') { return; }
    });

    function doDeletePreset(name) {
      postJson('/api/segatools/presets', { action: 'delete', name: name }).then(function (r) {
        if (r && r.ok) {
          log('已删除预设「' + name + '」');
          toastMessage('已删除');
          st.name = ''; st.saved = null; st.draft = null; st.dirty = false; st.mode = 'preset';
          loadList().then(function () {
            if (st.list.length) select(st.list[0].name, true); else iniMode(true);
            paintSegatoolsSummary();
          });
        } else toastMessage((r && r.error) || '删除失败');
      });
    }

    wrap.addEventListener('input', function (e) {
      var t = e.target;
      if (!t || !t.getAttribute || t.getAttribute('data-k') == null) return;
      var key = t.getAttribute('data-k');
      var sec = ((st.draft || {})[st.sec]) || {};
      sec[key] = t.value;
      st.dirty = st.mode === 'ini' ? !sgSame(st.draft, iniSections()) : !sgSame(st.draft, st.saved);
      var row = t.closest('.sgm-row');
      if (row) {
        var fv = st.fileVals[st.sec + '.' + key];
        row.classList.toggle('diff', String(fv == null ? '' : fv) !== String(t.value));
      }
      renderHead(); renderTabs(); renderActions(); renderRailAct();
    });

    function restore() {
      cskConfirm({
        title: '用备份还原 segatools.ini',
        okLabel: '还原',
        cancelLabel: '算了',
        sections: [
          { t: '会用备份覆盖当前 ini', html: '上一次写入前留的那份备份（在 <code>backups\\</code>）会覆盖现在的 <code>segatools.ini</code>。' },
          { t: '注意', html: '这次还原之后，再写文件时 <code>.bak</code> 会被替换成还原前的版本。' }
        ]
      }).then(function (go) {
        if (!go) return;
        postJson('/api/segatools', { restore: true, confirm: true }).then(function (r) {
          if (r && r.ok) {
            log('已用备份还原 segatools.ini');
            toastMessage('已还原');
            loadIni().then(function () {
              if (st.mode === 'ini') { st.draft = iniSections(); st.saved = sgClone(st.draft); st.dirty = false; }
              renderAll(); paintSegatoolsSummary();
            });
          } else { toastMessage((r && r.error) || '还原失败'); log('还原失败'); }
        });
      });
    }

    function closeDlg() {
      var done = function () {
        if (wrap.parentNode) wrap.parentNode.removeChild(wrap);
        document.removeEventListener('keydown', onKey, true);
        SGM = null;
        paintSegatoolsSummary();
      };
      if (!st.dirty) { done(); return; }
      cskConfirm({
        title: '还有没保存的改动',
        okLabel: '丢掉并关闭',
        cancelLabel: '回去继续',
        sections: [{ t: '会丢什么',
                     html: '预设里没保存的修改、ini 里没写入的改动，关了之后就没了。segatools.ini 本身保持现在的样子。' }]
      }).then(function (go) { if (go) done(); });
    }

    /* ---------------- 启动 ---------------- */
    loadIni().then(loadList).then(function () {
      var pick = st.active || (st.list[0] && st.list[0].name) || '';
      if (pick) select(pick, true); else iniMode(true);
      log('就绪：' + st.list.length + ' 个预设' + (st.active ? ('，当前「' + st.active + '」') : ''));
    });
  }

  var DM_RES = [[1920,1080],[2560,1440],[1280,720],[3840,2160]];

  function ensureDisplaySlim() {
    var card = document.getElementById('cardDisplay');
    if (!card || card.getAttribute('data-slim')) return;
    card.setAttribute('data-slim', '1');
    card.classList.add('dm-slim');
    var sum = document.createElement('div');
    sum.className = 'csk-dm-sum';
    sum.innerHTML =
      '<span class="k">当前</span><span class="v" id="dmCurV">—</span>' +
      '<span class="k">启动时</span><span class="v" id="dmTgtV">—</span>' +
      '<span class="grow"></span>' +
      '<button class="sm ghost" id="dmOpenBtn">打开设置</button>';
    var h = card.querySelector('.card-h');
    if (h && h.nextSibling) card.insertBefore(sum, h.nextSibling); else card.appendChild(sum);
    var btn = sum.querySelector('#dmOpenBtn');
    if (btn) btn.addEventListener('click', openDisplayModal);
    paintDisplaySummary();
  }

  function paintDisplaySummary() {
    var cur = document.getElementById('dmCurV');
    var tgt = document.getElementById('dmTgtV');
    if (!cur || !tgt) return;
    getJson('/api/display').then(function (d) {
      if (!d || !d.ok) { cur.textContent = '读取失败'; stCls(cur, 'st-bad'); return; }
      var c = d.current;
      cur.textContent = c ? (c.width + '×' + c.height + ' @' + c.hz + 'Hz') : '未知';
      stCls(cur, c ? '' : 'st-dim');
      var t = d.target || {};
      tgt.textContent = (t.w || 1920) + '×' + (t.h || 1080) + ' @' + (t.hz || 120) + 'Hz' +
        (t.auto === false ? '（不自动切）' : '');
      // 「启动时」是计划值，和当前不同是正常的，不该染成"待处理"色；
      // 只有"不自动切"这种真的需要注意的情况才压灰。
      stCls(tgt, t.auto === false ? 'st-dim' : '');
    }).catch(function () { stCls(cur, 'st-bad'); });
  }

  /* 二次确认：改显示器前先说清楚会发生什么 */
  function showDisplayConfirm(host, title, html, onOk) {
    var old = document.getElementById('cskDmConfirm');
    if (old && old.parentNode) old.parentNode.removeChild(old);
    var box = document.createElement('div');
    box.id = 'cskDmConfirm';
    box.className = 'csk-consent';
    box.style.zIndex = '320';   // 必须高于所有弹窗（.csk-consent 是 200）
    box.innerHTML =
      '<div class="cc-card" role="dialog" aria-modal="true" style="max-width:420px">' +
        '<div class="cc-h">' + title + '</div>' +
        '<div class="cc-body"><div class="cc-sec"><div class="cc-d" style="white-space:pre-line">' + html + '</div></div></div>' +
        '<div class="cc-foot">' +
          '<button class="sm ghost" data-dc="no">取消</button>' +
          '<button class="sm pri" data-dc="yes">确认</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(box);
    box.addEventListener('click', function (e) {
      if (e.target === box) { box.parentNode.removeChild(box); return; }
      var b = e.target.closest ? e.target.closest('[data-dc]') : null;
      if (!b) return;
      if (b.getAttribute('data-dc') === 'yes') { box.parentNode.removeChild(box); onOk(); }
      else box.parentNode.removeChild(box);
    });
  }

  function openDisplayModal() {
    var old = document.getElementById('cskDisplayDlg');
    if (old && old.parentNode) old.parentNode.removeChild(old);
    getJson('/api/display').then(function (d) {
      var t = (d && d.target) || { w: 1920, h: 1080, hz: 120, auto: true };
      var wrap = document.createElement('div');
      wrap.id = 'cskDisplayDlg';
      wrap.className = 'csk-consent';
      var opts = DM_RES.map(function (r) {
        var sel = (r[0] === t.w && r[1] === t.h) ? ' selected' : '';
        return '<option value="' + r.join('x') + '"' + sel + '>' + r[0] + '×' + r[1] + '</option>';
      }).join('');
      var curTxt = d && d.current ? (d.current.width + '×' + d.current.height + ' @' + d.current.hz + 'Hz') : '未知';
      wrap.innerHTML =
        '<div class="cc-card" role="dialog" aria-modal="true">' +
          '<div class="cc-h">显示模式</div>' +
          '<div class="cc-body">' +
            '<div class="cc-sec"><div class="cc-d">当前主显示器：<b>' + curTxt + '</b></div></div>' +
            '<div class="cc-sec">' +
              '<div class="cc-t">启动游戏时切到</div>' +
              '<div style="display:flex;gap:10px">' +
                '<select id="dmDlgRes" class="sb-in" style="flex:1;min-width:0">' + opts + '</select>' +
                '<select id="dmDlgHz" class="sb-in" style="flex:1;min-width:0"></select>' +
              '</div>' +
            '</div>' +
            '<div class="cc-sec"><div class="cc-t">自动切换</div>' +
              '<div class="cc-d"><label><input type="checkbox" id="dmDlgAuto"' + (t.auto === false ? '' : ' checked') + '> ' +
              '启动游戏前切到上面这套，退出后还原</label></div></div>' +
            '<div class="cc-sec"><div class="cc-d">只改主显示器；目标刷新率不支持时退到不高于它的最高值。</div></div>' +
          '</div>' +
          '<div class="cc-foot">' +
            '<button class="sm ghost" data-dd="restore">恢复原模式</button>' +
            '<button class="sm ghost" data-dd="now">立即应用</button>' +
            '<button class="sm pri" data-dd="save">保存</button>' +
          '</div>' +
        '</div>';
      document.body.appendChild(wrap);

      function fillHz(modes, want) {
        var hz = document.getElementById('dmDlgHz');
        if (!hz) return;
        var list = (modes && modes.length) ? modes : [60, 120];
        hz.innerHTML = list.map(function (f) {
          return '<option value="' + f + '"' + (f === want ? ' selected' : '') + '>' + f + ' Hz</option>';
        }).join('');
      }
      fillHz(d && d.modes, t.hz);

      var resSel = document.getElementById('dmDlgRes');
      if (resSel) resSel.addEventListener('change', function () {
        var p = this.value.split('x');
        getJson('/api/display?w=' + p[0] + '&h=' + p[1]).then(function (r) {
          fillHz(r && r.modes, t.hz);
        }).catch(function () {});
      });

      function curTarget() {
        var p = (document.getElementById('dmDlgRes') || {}).value.split('x');
        return {
          w: parseInt(p[0], 10) || 1920,
          h: parseInt(p[1], 10) || 1080,
          hz: parseInt((document.getElementById('dmDlgHz') || {}).value, 10) || 120,
          auto: !!(document.getElementById('dmDlgAuto') || {}).checked
        };
      }

      wrap.addEventListener('click', function (e) {
        if (e.target === wrap) { wrap.parentNode.removeChild(wrap); return; }
        var b = e.target.closest ? e.target.closest('[data-dd]') : null;
        if (!b) return;
        var act = b.getAttribute('data-dd');
        // 会真正改显示器/系统状态的两步：先确认（A2 规则：可逆但影响运行的改动要提示）
        if (act === 'restore' || act === 'now') {
          var t3 = curTarget();
          var cur = d && d.current ? (d.current.width + '×' + d.current.height + ' @' + d.current.hz + 'Hz') : '未知';
          var text = act === 'restore'
            ? ('把主显示器恢复成启动器记录的原始模式。\n\n当前：' + cur)
            : ('把主显示器从 <b>' + cur + '</b> 切到 <b>' + t3.w + '×' + t3.h + ' @' + t3.hz + 'Hz</b>。\n\n桌面会黑一下，几秒内回来；不满意可点「恢复原模式」。');
          showDisplayConfirm(wrap, act === 'restore' ? '恢复原模式' : '切换显示模式', text, function () {
            var payload = act === 'restore'
              ? { action: 'restore' }
              : { action: 'apply', w: t3.w, h: t3.h, hz: t3.hz };
            postJson('/api/display', payload).then(function (r) {
              if (r && r.ok) {
                toastMessage(act === 'restore' ? '已恢复原模式' : ('已切到 ' + t3.w + '×' + t3.h + ' @' + t3.hz));
              } else {
                toastMessage((act === 'restore' ? '恢复失败：' : '切换失败：') + ((r && r.msg) || '未知'));
              }
              paintDisplaySummary();
            });
          });
          return;
        }
        var t2 = curTarget();
        // 保存 = 改 <游戏>\bin\start.bat 里的 DISP_W/H/HZ —— 先拿计划，再确认
        postJson('/api/display', { action: 'target', w: t2.w, h: t2.h, hz: t2.hz }).then(function (r) {
          if (r && r.ok) {   // 已经写过（极少见）
            toastMessage('已写入 start.bat：' + t2.w + '×' + t2.h + ' @' + t2.hz);
            wrap.parentNode.removeChild(wrap);
            paintDisplaySummary();
            return;
          }
          if (!r || !r.needs_confirm) { toastMessage('保存失败：' + ((r && r.error) || '未知')); return; }
          var f = r.from || {}, to = r.to || {};
          var fmt = function (o) { return (o.w || 0) + '×' + (o.h || 0) + ' @' + (o.hz || 0) + 'Hz'; };
          showDisplayConfirm(wrap, '修改 start.bat', 
            '将修改游戏目录下的文件：\n\n' + r.path + '\n\n' +
            'DISP_W/H/HZ：' + fmt(f) + ' → ' + fmt(to) + '\n\n' +
            '原文件会先备份到启动器数据目录 backups\\。\n这个改动决定"启动游戏时切到哪个分辨率"，下次启动生效。',
            function () {
              postJson('/api/display', { action: 'target', w: t2.w, h: t2.h, hz: t2.hz, confirm: true }).then(function (r2) {
                if (r2 && r2.ok) {
                  toastMessage('已写入 start.bat：' + t2.w + '×' + t2.h + ' @' + t2.hz);
                  wrap.parentNode.removeChild(wrap);
                  paintDisplaySummary();
                } else toastMessage('写入失败：' + ((r2 && r2.error) || '未知'));
              });
            });
        });
      });
    }).catch(function () { toastMessage('读取显示信息失败'); });
  }

  function openCacheLimit() {
    var cur = 200;
    try {
      var st = (READY_ST.settings || {}).dirs || [];
      for (var i = 0; i < st.length; i++) if (st[i].name === 'cache') cur = st[i].limit_mb | 0;
    } catch (e) {}
    var old = document.getElementById('cskCacheLimit');
    if (old && old.parentNode) old.parentNode.removeChild(old);
    var wrap = document.createElement('div');
    wrap.id = 'cskCacheLimit';
    wrap.className = 'csk-consent';
    wrap.innerHTML =
      '<div class="cc-card" role="dialog" aria-modal="true">' +
        '<div class="cc-h">封面缓存上限</div>' +
        '<div class="cc-body">' +
          '<div class="cc-sec"><div class="cc-t">上限（MB）</div>' +
            '<div class="cc-d"><input id="clMb" class="sb-in" inputmode="numeric" value="' + cur + '"></div></div>' +
          '<div class="cc-sec"><div class="cc-d">超过这个大小，启动器会在后台按"最久没动过"删到 90%。' +
            '填 <b>0</b> 表示不自动清。</div></div>' +
        '</div>' +
        '<div class="cc-foot">' +
          '<button class="sm ghost" data-cl="cancel">取消</button>' +
          '<button class="sm pri" data-cl="ok">保存</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(wrap);
    var inp = document.getElementById('clMb');
    if (inp) { inp.focus(); inp.select(); }
    wrap.addEventListener('click', function (e) {
      if (e.target === wrap) { wrap.parentNode.removeChild(wrap); return; }
      var b = e.target.closest ? e.target.closest('[data-cl]') : null;
      if (!b) return;
      if (b.getAttribute('data-cl') === 'cancel') { wrap.parentNode.removeChild(wrap); return; }
      var mb = parseInt((document.getElementById('clMb') || {}).value, 10);
      if (isNaN(mb) || mb < 0) { toastMessage('填个 0 或正整数'); return; }
      postJson('/api/cache/limit', { mb: mb }).then(function (d) {
        if (d && d.ok) {
          toastMessage('上限已设为 ' + (mb > 0 ? (mb + ' MB') : '不限'));
          wrap.parentNode.removeChild(wrap);
          refreshReady();
        } else {
          toastMessage('保存失败：' + ((d && d.error) || '未知'));
        }
      });
    });
  }

  /* 复位单个数据文件：点歌队列 / 叠层布局 / 显示开关。
     删之前留 .bak，删完界面会回到"默认"状态。 */
  var RESET_META = {
    songrequest: { label: '点歌队列', what: '队列里排着的歌全部清空', back: '插件会当成空队列重新开始' },
    uiflags: { label: '显示开关', what: '「显示 xx」那排开关全部回到默认', back: 'OBS 那边读到的也是默认值' }
  };

  function resetData(target) {
    var meta = RESET_META[target] || { label: target, what: '', back: '' };
    postJson('/api/data/reset', { target: target }).then(function (d) {
      if (!d || (!d.needs_confirm && !d.ok)) { toastMessage((d && d.error) || '复位不了'); return; }
      cskConfirm({
        title: meta.label + ' · 恢复默认',
        okLabel: '确定复位',
        sections: [
          { t: '会做什么', html: meta.what + '<br><code>' + esc(d.path) + '</code>' },
          { t: '影响', html: meta.back + '。' },
          { t: '还原', html: '原文件会留成 <code>' + esc(String(d.path).split('\\').pop()) +
              '.bak-时间戳</code>，想退就覆盖回去。' },
          { t: '注意', html: d.game_running
              ? '<b>游戏正在运行</b>：插件可能马上把它又写回去，建议先关游戏。'
              : '建议游戏关着的时候做，避免插件把旧值又写回来。' }
        ]
      }).then(function (go) {
        if (!go) return;
        postJson('/api/data/reset', { target: target, confirm: true }).then(function (r) {
          if (r && r.ok) {
            toastMessage(meta.label + ' 已恢复默认');
            refreshReady();
          } else {
            toastMessage('复位失败：' + ((r && r.error) || '未知'));
          }
        });
      });
    });
  }

  /* 清理可再生数据：先问"删多少"，确认了才动。只删文件，不删目录。 */
  function purgeData(target) {
    var label = target === 'cache' ? '封面缓存' : '日志';
    postJson('/api/data/purge', { target: target }).then(function (d) {
      if (!d || !d.needs_confirm) { toastMessage((d && d.error) || '清理不了'); return; }
      cskConfirm({
        title: '清理' + label,
        okLabel: '删除',
        sections: [
          { t: '会删什么', html: '<code>' + esc(d.path) + '</code><br>共 ' +
              (d.files | 0) + ' 个文件 · ' + fmtBytes(d.bytes) },
          { t: '影响', html: '这些都是可再生的：以后用到时会自动重新生成 / 重新下载。' +
              '不碰配置、成绩、点歌队列。' },
          { t: '还原', html: '删了就没了，但内容能再生，不需要备份。' }
        ]
      }).then(function (go) {
        if (!go) return;
        postJson('/api/data/purge', { target: target, confirm: true }).then(function (r) {
          if (r && r.ok) {
            toastMessage('已清理 ' + (r.deleted | 0) + ' 个文件（' + fmtBytes(r.bytes) + '）');
            refreshReady();
          } else {
            toastMessage('清理失败：' + ((r && r.error) || '未知'));
          }
        });
      });
    });
  }

  /* 导入成绩：文件是整份的，没有"挑几首"；只回答"这份有多少 / 现在有多少 / 覆盖到哪"。 */
  /* ---------------- 实验性：从私服抓取成绩（弹窗） ----------------
     入口藏在「个人成绩」卡的最后一行，是个小号链接；点进来先看风险，
     勾选 -> 二次确认 -> 才出现表单。故意多一层，因为这东西会替机台建会话。 */
  var SF = { file: '', hits: [] };
  var SF_IN = 'width:100%;height:34px;padding:0 10px;border:1px solid #e3e3ea;border-radius:8px;' +
              'font-size:13px;background:#fff;color:#16161a;box-sizing:border-box';
  var SF_ROW = 'display:grid;grid-template-columns:92px 1fr;gap:10px;align-items:center;margin:10px 0';

  function sfWarn() {
    return '<div class="cc-sec cc-sum" style="border-color:#f3d3a8;background:#fff9ef">' +
        '<div class="cc-t" style="color:#a35b00">状态：实验性功能，不成熟</div>' +
        '<div class="cc-d">协议是从真实抓包里逆推出来的，只验证过少数几台服务器，' +
          '<b>没有回归测试</b>。服务器换端、改版本、或者换一台服，都可能直接失效、只读到一部分、' +
          '甚至把成绩读错。</div>' +
        '<div class="cc-d" style="margin-top:6px">失败时不会写坏你的存档：本功能只发 ' +
          '<code>PowerOn</code> 和 <code>GetUser*</code> 查询，永远不发 <code>UpsertUserAll</code>。' +
          '但「读不全 / 读错」是真实存在的可能，结果要自己核一遍。</div></div>' +
      '<div class="cc-sec cc-sum" style="border-color:#f0c2c2;background:#fff6f6">' +
        '<div class="cc-t" style="color:#b32424">风险：会被当成一台真机台</div>' +
        '<div class="cc-d">服务器看到的是你的机台序列号在登录。' +
          '<b>同一个机台号互斥</b>：这台机台正在游戏时抓取，会把它的会话顶掉、直接掉线。' +
          '短时间内反复调用，服务端日志里会留下明显痕迹，<b>部分私服可能因此限制或封禁</b>。</div>' +
        '<div class="cc-d" style="margin-top:6px">抓下来的文件里是明文成绩和 userId，' +
          '用完记得在表单里点「清理抓包」。只应抓取<b>你自己的账号</b>。</div></div>' +
      '<div class="cc-sec cc-sum">' +
        '<div class="cc-t">「扫描抓包」会做什么 · 你要先做什么</div>' +
        '<div class="cc-d">它只读本机 <code>chunithm-datasync\\capture\\</code> 里最新的 pcapng，' +
          '从里面解出你的 userId 和玩家名。<b>不联网、不发请求、不改任何文件。</b></div>' +
        '<div class="cc-d" style="margin-top:6px">需要你先做的：运行一次 <code>capture_login.bat</code>' +
          '（右键 → 以管理员身份运行），然后<b>进一次游戏</b>，看到选歌界面就行、不用真打，' +
          '再回到黑窗口按任意键结束。之后点「扫描抓包」就能自动带出 userId。</div>' +
      '</div>' +
      '<div class="cc-sec cc-sum">' +
        '<div class="cc-t">服务器信息要自己填 · 这里不预置任何服务器</div>' +
        '<div class="cc-d">抓取前你需要两样东西：<b>服务器档案名</b>和<b>玩家 userId</b>。</div>' +
        '<div class="cc-d" style="margin-top:6px">① 档案名：在 <code>chunithm-datasync\\servers.json</code> 里自己写一条' +
          '（复制同目录的 <code>servers.example.json</code> 改），字段就是协议要用的那几项：' +
          '<code>host / port / path / cid / host_hdr / poweron / extra</code>。</div>' +
        '<div class="cc-d" style="margin-top:6px">② 这些值从哪来：抓一次游戏启动时的 <code>PowerOn</code> 请求' +
          '（Wireshark / Fiddler 都行），看目标 IP、端口、Host 和路径前缀；或者直接问服主要' +
          '「ChusanServlet 的地址和版本路径」。<code>cid</code> 用你自己机台的 11 位序列号。</div>' +
        '<div class="cc-d" style="margin-top:6px">③ userId：点上面的「扫描抓包」自动读，或者问服主。</div>' +
      '</div>' +
      '<div class="cc-sec cc-sum">' +
        '<div class="cc-t">出问题怎么办</div>' +
        '<div class="cc-d">关掉这个窗口什么都不会发生（不发请求、不写文件）。' +
          '已经抓过的文件用表单里的「清理抓包」删掉；如果服务器那边有异常登录记录，' +
          '找服主说明是你本人操作、不是被盗。</div>' +
      '</div>';
  }

  function openScoreFetch() {
    var old = document.getElementById('cskScoreModal');
    if (old && old.parentNode) old.parentNode.removeChild(old);

    var wrap = document.createElement('div');
    wrap.id = 'cskScoreModal';
    wrap.className = 'csk-consent';
    wrap.innerHTML =
      '<div class="cc-card cc-wide" role="dialog" aria-modal="true" style="max-width:560px">' +
        '<div class="cc-h">从私服抓取成绩 <span style="font-size:11px;font-weight:700;' +
          'color:#8a6a10;background:#fff3d6;border:1px solid #e9c46a;border-radius:6px;padding:1px 6px;' +
          'margin-left:6px;vertical-align:2px">实验性 · 未成熟</span></div>' +
        '<div class="cc-body" id="sfBody">' + sfWarn() +
          '<label style="display:flex;gap:8px;align-items:flex-start;margin-top:14px;font-size:13px;line-height:1.5">' +
            '<input type="checkbox" id="sfAck" style="margin-top:2px">' +
            '<span>我明白这是<b>不成熟功能</b>：可能失败、可能把正在游戏的机台顶下线、' +
            '也可能被服务端限制；我只抓取<b>我本人</b>的账号，结果自己核对。</span>' +
          '</label>' +
        '</div>' +
        '<div class="cc-foot">' +
          '<button class="sm ghost" data-sf="cancel">取消</button>' +
          '<button class="sm pri" data-sf="next" disabled>我了解，继续</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(wrap);

    var ack = wrap.querySelector('#sfAck');
    var next = wrap.querySelector('[data-sf="next"]');
    ack.onchange = function () { next.disabled = !ack.checked; };

    wrap.addEventListener('click', function (e) {
      if (e.target === wrap) { close(); return; }
      var b = e.target.closest ? e.target.closest('[data-sf]') : null;
      if (!b) return;
      var act = b.getAttribute('data-sf');
      if (act === 'cancel' || act === 'close') { close(); return; }
      if (act === 'next') { secondConfirm(); return; }
      if (act === 'scan') { doScan(); return; }
      if (act === 'fetch') { doFetch(); return; }
      if (act === 'apply') { doApply(); return; }
      if (act === 'cleanup') { doCleanup(); return; }
    });

    function close() { if (wrap.parentNode) wrap.parentNode.removeChild(wrap); }

    function secondConfirm() {
      cskConfirm({
        title: '再确认一次',
        okLabel: '我确认，继续',
        cancelLabel: '算了',
        sections: [
          { t: '将要发生什么',
            html: '连接私服 → 用你的机台号发一次 PowerOn → 分页读取该 userId 的全部成绩。' },
          { t: '可能的影响',
            html: '机台会话会被新建；<b>同一机台号正在游戏时会掉线</b>。' +
                  '服务端日志里会留下一条机台登录记录。' },
          { t: '不会做什么',
            html: '不写回服务器、不改游戏目录里的任何文件、不上传你的数据。' }
        ]
      }).then(function (ok) { if (ok) showForm(); });
    }

    function showForm() {
      var body = wrap.querySelector('#sfBody');
      body.innerHTML =
        '<div class="sf-form-warn">实验性 · 不成熟：可能读不全、读错或中途失败。' +
          '抓完先核对条数，再决定要不要写入 best.json。</div>' +
        '<div style="' + SF_ROW + '"><span style="color:#6b6b76;font-size:13px">服务器</span>' +
          '<input id="sfProfile" placeholder="servers.json 里的键名（自己填）" style="' + SF_IN + '"></div>' +
        '<div style="' + SF_ROW + '"><span style="color:#6b6b76;font-size:13px">玩家 userId</span>' +
          '<div style="display:flex;gap:8px">' +
            '<input id="sfUser" placeholder="不知道就先点「扫描抓包」" style="' + SF_IN + '">' +
          '</div></div>' +
        '<div style="' + SF_ROW + '"><span style="color:#6b6b76;font-size:13px">上限条数</span>' +
          '<input id="sfMax" value="4000" style="' + SF_IN + '"></div>' +
        '<div id="sfLog" style="margin-top:12px;font-family:Consolas,monospace;font-size:12px;' +
          'line-height:1.6;color:#555;white-space:pre-wrap;max-height:180px;overflow:auto;' +
          'background:#fafafa;border:1px solid #eee;border-radius:8px;padding:10px;min-height:40px">' +
          '先「扫描抓包」拿 userId，再「开始抓取」。' +
        '</div>';
      var foot = wrap.querySelector('.cc-foot');
      foot.innerHTML =
        '<button class="sm ghost" data-sf="close">关闭</button>' +
        '<button class="sm ghost" data-sf="scan">扫描抓包</button>' +
        '<button class="sm pri" data-sf="fetch">开始抓取</button>' +
        '<button class="sm ghost" data-sf="apply" disabled>写入 best.json</button>' +
        '<button class="sm ghost" data-sf="cleanup" title="删掉 capture 里的 pcapng/etl">清理抓包</button>';
    }

    function log(msg) {
      var el = wrap.querySelector('#sfLog');
      if (el) el.textContent = msg;
    }

    function doScan() {
      log('扫描 capture 里最新的 pcapng…');
      postJson('/api/score/scan', {}).then(function (d) {
        if (!d || !d.ok) { log((d && d.error) || '扫描失败'); return; }
        var hits = d.hits || [];
        SF.hits = hits;
        if (!hits.length) {
          log('包里没有 userId。\n确认抓包时真的进过游戏（要到选歌界面）。');
          return;
        }
        log('抓到 ' + (d.at || '') + '：\n' + hits.map(function (h) {
          return '  userId ' + h.userId + '   ' + (h.userName || '—');
        }).join('\n'));
        var u = wrap.querySelector('#sfUser');
        if (u && !u.value) u.value = hits[0].userId;
      });
    }

    function doFetch() {
      var profile = wrap.querySelector('#sfProfile').value;
      var uid = (wrap.querySelector('#sfUser').value || '').trim();
      var max = parseInt(wrap.querySelector('#sfMax').value || '4000', 10) || 4000;
      if (!uid) { log('先填 userId，或点「扫描抓包」自动带出来'); return; }
      var btn = wrap.querySelector('[data-sf="fetch"]');
      btn.disabled = true;
      log('正在从 ' + profile + ' 拉成绩…');
      postJson('/api/score/fetch', { profile: profile, user_id: uid, max: max }).then(function (d) {
        btn.disabled = false;
        if (!d || !d.ok) { log('失败：\n' + ((d && (d.err || d.error)) || '') + '\n' + ((d && d.log) || '')); return; }
        SF.file = d.file || '';
        var ap = wrap.querySelector('[data-sf="apply"]');
        if (ap) ap.disabled = !SF.file;
        log('完成：' + (d.file || '') + '\n' + (d.log || ''));
      });
    }

    function doCleanup() {
      cskConfirm({
        title: '清理抓包',
        okLabel: '删掉抓包文件',
        sections: [
          { t: '会删什么', html: 'capture\\ 目录下的 <code>*.pcapng</code> 和 <code>*.etl</code>。' },
          { t: '为什么', html: '抓包里是明文成绩报文（userId、玩家名、分数），留在磁盘上就是一份副本。' +
              '已经抓好的成绩 json 不受影响。' }
        ]
      }).then(function (ok) {
        if (!ok) return;
        postJson('/api/score/cleanup', { scope: 'capture' }).then(function (d) {
          if (!d || !d.ok) { log('清理失败：' + ((d && d.error) || '')); return; }
          log('已删除 ' + (d.deleted | 0) + ' 个文件（' + (d.mb || 0) + ' MB）');
        });
      });
    }

    function doApply() {
      if (!SF.file) return;
      var btn = wrap.querySelector('[data-sf="apply"]');
      if (btn) btn.disabled = true;
      log('正在合并进 best.json…');
      var profile = wrap.querySelector('#sfProfile') ? wrap.querySelector('#sfProfile').value : '';
      var uid = wrap.querySelector('#sfUser') ? (wrap.querySelector('#sfUser').value || '').trim() : '';
      postJson('/api/score/apply', { file: SF.file, profile: profile, user_id: uid }).then(function (d) {
        if (btn) btn.disabled = false;
        log((d && d.ok ? '已写入 best.json\n' : '写入失败：\n') + ((d && (d.log || d.err || d.error)) || ''));
        if (d && d.ok) loadPluginConfig();
      });
    }
  }

  window.__cskScoreFetch = openScoreFetch;   // 自检/截图用

  function openBestImport() {
    toastMessage('正在选成绩文件…');
    postJson('/api/best/import', {}).then(function (d) {
      if (!d) { toastMessage('没有响应'); return; }
      if (d.canceled) return;
      if (!d.ok && !d.needs_confirm) { toastMessage(d.error || '导入失败'); return; }
      cskConfirm({
        title: '导入成绩（覆盖当前这张卡）',
        okLabel: '导入并覆盖',
        sections: [
          { t: '选的文件', html: '<code>' + esc(d.file) + '</code>' },
          { t: '里面有', html: (d.items | 0) + ' 条成绩，覆盖 ' + (d.songs | 0) + ' 首' },
          { t: '现在这份', html: (d.current_items | 0) + ' 条' },
          { t: '会写到', html: '<code>' + esc(d.target) + '</code>' +
              (d.card_target ? ('<br>以及这张卡自己的存档：<code>' + esc(d.card_target) + '</code>' +
                (d.card_masked ? '（' + esc(d.card_masked) + '）' : '')) : '') },
          { t: '还原', html: '旧的会留成 <code>best.json.bak-时间戳</code>，想退就把它覆盖回去。' }
        ]
      }).then(function (go) {
        if (!go) return;
        postJson('/api/best/import', { path: d.file, confirm: true }).then(function (r) {
          if (r && r.ok) {
            toastMessage('成绩已导入：' + (r.items | 0) + ' 条 / ' + (r.songs | 0) + ' 首');
            refreshReady();
          } else {
            toastMessage('导入失败：' + ((r && r.error) || '未知'));
          }
        });
      });
    });
  }

  function openSongBrowser() {
    var old = document.getElementById('cskSongs');
    if (old && old.parentNode) old.parentNode.removeChild(old);

    var wrap = document.createElement('div');
    wrap.id = 'cskSongs';
    wrap.className = 'csk-consent';
    wrap.innerHTML =
      '<div class="cc-card cc-wide" role="dialog" aria-modal="true">' +
        '<div class="cc-h">歌曲库<span class="sb-count" id="sbCount"></span></div>' +
        '<div class="cc-body sb-body">' +
          '<div class="sb-grid">' +
            '<input id="sbQ" class="sb-q" placeholder="搜歌名 / 曲师 / ID">' +
            '<select id="sbVer" title="版本"><option value="">全部版本</option></select>' +
            '<select id="sbGenre" title="分类"><option value="">全部分类</option></select>' +
            '<select id="sbLevel" title="等级"><option value="">全部等级</option></select>' +
            '<select id="sbSort" title="排序">' +
              '<option value="id">按 ID</option><option value="title">按曲名</option>' +
              '<option value="level">按定数</option></select>' +
          '</div>' +
          '<div id="sbOut"></div>' +
        '</div>' +
        '<div class="cc-foot"><span class="sb-info" id="sbInfo"></span>' +
          '<button class="sm ghost" data-sb="close">关闭</button></div>' +
      '</div>';
    document.body.appendChild(wrap);

    function close() {
      if (wrap.parentNode) wrap.parentNode.removeChild(wrap);
      document.removeEventListener('keydown', onKey);
    }
    function onKey(e) { if (e.key === 'Escape') close(); }
    document.addEventListener('keydown', onKey);
    wrap.addEventListener('click', function (e) {
      if (e.target === wrap) { close(); return; }
      var b = e.target.closest ? e.target.closest('[data-sb]') : null;
      if (b && b.getAttribute('data-sb') === 'close') close();
    });

    function val(id) { var el = document.getElementById(id); return el ? el.value : ''; }

    function query() {
      var p = [];
      var q = val('sbQ').trim();
      if (q) p.push('q=' + encodeURIComponent(q));
      if (val('sbVer')) p.push('version=' + encodeURIComponent(val('sbVer')));
      if (val('sbGenre')) p.push('genre=' + encodeURIComponent(val('sbGenre')));
      if (val('sbLevel')) p.push('level=' + encodeURIComponent(val('sbLevel')));
      p.push('sort=' + (val('sbSort') || 'id'));
      p.push('limit=300');
      return '/api/songdb/search?' + p.join('&');
    }

    function diffsHtml(s) {
      var out = [];
      (s.diffs || []).forEach(function (v, k) {
        var lab = lvLabel(v);
        if (lab) out.push('<span class="lv"><b>' + SONG_DIFF_SHORT[k] + '</b>' + lab +
          '<em>' + v.toFixed(1) + '</em></span>');
      });
      return out.join('');
    }

    function render(d) {
      var out = document.getElementById('sbOut');
      if (!out) return;
      if (!d || !d.ok) { out.innerHTML = '<div class="dd">查询失败</div>'; return; }
      if (!d.exists) { out.innerHTML = '<div class="dd">还没有曲库，先回卡片点「同步」</div>'; return; }
      var count = document.getElementById('sbCount');
      if (count) count.textContent = '曲库 ' + d.all + ' 首';
      var head = '<div class="sb-hit">命中 ' + d.total + ' 首' +
        (d.total > d.items.length ? ('，只显示前 ' + d.items.length + ' 首') : '') + '</div>';
      if (!d.items.length) { out.innerHTML = head + '<div class="dd">没有符合条件的歌</div>'; return; }
      out.innerHTML = head + d.items.map(function (s) {
        var meta = [];
        if (s.genre) meta.push(esc(s.genre));
        if (s.version) meta.push(esc(s.version));
        return '<div class="ditem"><div class="dtop">' +
          '<span class="sid">#' + s.id + '</span>' +
          '<span class="dn">' + esc(s.title) + '</span>' +
          '<span class="dact"><span class="ds">' + esc(s.artist) + '</span></span>' +
          '</div><div class="dd">' + diffsHtml(s) +
          (meta.length ? ('<span class="smeta">' + meta.join(' · ') + '</span>') : '') +
          '</div></div>';
      }).join('');
    }

    function run() {
      getJson(query()).then(render).catch(function () {
        var out = document.getElementById('sbOut');
        if (out) out.innerHTML = '<div class="dd">查询失败</div>';
      });
    }
    function debounced() { clearTimeout(_sbTimer); _sbTimer = setTimeout(run, 250); }

    var q = document.getElementById('sbQ');
    if (q) q.addEventListener('input', debounced);
    ['sbVer', 'sbGenre', 'sbLevel', 'sbSort'].forEach(function (id) {
      var el = document.getElementById(id);
      if (el) el.addEventListener('change', run);
    });

    getJson('/api/songdb/meta').then(function (m) {
      if (!m || !m.ok) return;
      function fill(id, list) {
        var sel = document.getElementById(id);
        if (!sel) return;
        (list || []).forEach(function (v) {
          var o = document.createElement('option');
          o.value = v;
          o.textContent = v;
          sel.appendChild(o);
        });
      }
      fill('sbVer', m.versions);
      fill('sbGenre', m.genres);
      fill('sbLevel', m.levels);
      var info = document.getElementById('sbInfo');
      if (info) info.textContent = m.exists ? ('共 ' + m.count + ' 首') : '还没有曲库';
    }).catch(function () {});

    run();
    if (q) q.focus();
  }





  /* ---------------- 账号卡号（游戏目录 bin\\DEVICE\\aime.txt） ----------------
     卡号只显示前 4 后 4；完整值不下发到界面。
     预设列表不摆在卡片里 —— 卡片只回答"现在是谁"，其余进弹窗。 */
  var CARD_ST = null;

  function ensureCardCard() {
    var sec = document.getElementById('pg-settings');
    if (!sec) return null;
    var box = document.getElementById('cardCard');
    if (box) return box;
    box = document.createElement('div');
    box.className = 'card';
    box.id = 'cardCard';
    box.innerHTML =
      '<div class="card-h">账号卡号</div>' +
      '<div id="cardBody"><div class="hint">读取中…</div></div>' +
      '<div class="hint" id="cardNote"></div>';
    // 摆在 Segatools 卡下面（用户要求）；它不在时退到显示模式卡前面，再不行放页首
    var segCard = document.getElementById('cardSegatools');
    var dispCard = document.getElementById('cardDisplay');
    if (segCard && segCard.parentNode === sec) sec.insertBefore(box, segCard.nextSibling);
    else if (dispCard && dispCard.parentNode === sec) sec.insertBefore(box, dispCard);
    else sec.insertBefore(box, sec.firstChild);
    return box;
  }

  function paintCardInfo(c) {
    CARD_ST = c;
    if (!ensureCardCard()) return;
    var body = document.getElementById('cardBody');
    if (!body) return;
    var list = c.presets || [];
    var names = list.map(function (p) { return p.name || '（未命名）'; }).slice(0, 3).join('、');
    body.innerHTML =
      '<div class="ditem"><div class="dtop">' +
        '<span class="dn">当前卡号</span>' +
        '<span class="ds' + (c.current_valid ? ' ok' : ' bad') + '">' +
          esc(c.current_masked || '（没有）') + '</span>' +
        '<span class="dact"><button class="sm ghost" data-card="manage">切换账号</button></span>' +
      '</div><div class="dd">' +
        esc(c.exists ? ('来源：' + c.path) : '这个目录下还没有 aime.txt') + '</div></div>' +
      (list.length ? '' : '<div class="hint" style="margin-top:8px">还没有保存过账号。点「切换账号」→ 新建预设。</div>');
    // 卡号卡的备注文字已按需求去掉（只在「还没有账号」时保留一句引导）
    // 卡片是这里才建出来的，所以绑定也放这里 —— 放到外面会赶在卡片存在之前，
    // 第一次点击就会没反应（要等下一轮 15 秒轮询才绑上）。
    wireCardActions();
  }

  function loadCardInfo() {
    return getJson('/api/card').then(function (c) {
      if (c && c.ok) paintCardInfo(c);
      if (document.getElementById('cskCards')) renderCardManager();
    }).catch(function () {});
  }

  /* 账号管理弹窗：列表 + 切换 / 改名 / 删除 + 新建 */
  function openCardManager() {
    var old = document.getElementById('cskCards');
    if (old && old.parentNode) old.parentNode.removeChild(old);
    var wrap = document.createElement('div');
    wrap.id = 'cskCards';
    wrap.className = 'csk-consent';
    wrap.innerHTML =
      '<div class="cc-card" role="dialog" aria-modal="true">' +
        '<div class="cc-h">账号卡号<span class="sb-count" id="cmCount"></span></div>' +
        '<div class="cc-body" id="cmBody"></div>' +
        '<div class="cc-foot">' +
          '<button class="sm pri" data-cm="new">新建预设</button>' +
          '<button class="sm ghost" data-cm="close">关闭</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(wrap);
    wrap.addEventListener('click', function (e) {
      if (e.target === wrap) { wrap.parentNode.removeChild(wrap); return; }
      var b = e.target.closest ? e.target.closest('[data-cm],[data-card]') : null;
      if (!b) return;
      var cm = b.getAttribute('data-cm');
      if (cm === 'close') { wrap.parentNode.removeChild(wrap); return; }
      if (cm === 'new') { openCardEditor(null); return; }
      var kind = b.getAttribute('data-card');
      var id = b.getAttribute('data-id');
      var preset = ((CARD_ST || {}).presets || []).filter(function (p) { return p.id === id; })[0];
      if (kind === 'edit') { openCardEditor(preset); return; }
      if (kind === 'del') { deleteCardPreset(id); return; }
      if (kind === 'switch') { switchCard(id); }
    });
    renderCardManager();
  }

  function renderCardManager() {
    var body = document.getElementById('cmBody');
    if (!body || !CARD_ST) return;
    var list = CARD_ST.presets || [];
    var count = document.getElementById('cmCount');
    if (count) count.textContent = CARD_ST.current_masked ? ('当前 ' + CARD_ST.current_masked) : '';
    if (!list.length) {
      body.innerHTML = '<div class="hint">还没有保存过账号。点下面「新建预设」把当前卡号存一份。</div>';
      return;
    }
    body.innerHTML = list.map(function (p) {
      return '<div class="ditem"><div class="dtop">' +
        '<span class="dn">' + esc(p.name || '（未命名）') + '</span>' +
        '<span class="ds' + (p.is_current ? ' ok' : '') + '">' + esc(p.masked) + '</span>' +
        '<span class="dact">' +
          (p.is_current ? '<span class="hint">当前</span>'
            : '<button class="sm ghost" data-card="switch" data-id="' + esc(p.id) + '">切换</button>') +
          '<button class="sm ghost" data-card="edit" data-id="' + esc(p.id) + '">改名</button>' +
          '<button class="sm ghost" data-card="del" data-id="' + esc(p.id) + '">删除</button>' +
        '</span></div><div class="dd">' +
          (p.is_current ? '正在用的就是这张'
            : (p.valid ? (p.has_scores ? '有成绩存档' : '还没有成绩存档') : '卡号无效')) +
        '</div></div>';
    }).join('');
  }

  function deleteCardPreset(id) {
    cskConfirm({
      title: '删除卡号预设',
      okLabel: '删除',
      sections: [{ t: '会做什么', html: '只删启动器里的这条记录，<b>不会动游戏里的 aime.txt</b>，也不动成绩文件。' }]
    }).then(function (go) {
      if (!go) return;
      postJson('/api/card/delete', { id: id }).then(function () { loadCardInfo(); });
    });
  }

  function switchCard(id) {
    postJson('/api/card/switch', { id: id }).then(function (d) {
      if (!d || !d.needs_confirm) {
        toastMessage((d && d.error) || '换不了');
        return;
      }
      cskConfirm({
        title: '切换账号卡号（改游戏文件）',
        okLabel: '写入 aime.txt',
        sections: [
          { t: '改哪个文件', html: '<code>' + esc(d.path) + '</code>' },
          { t: '改成什么', html: esc(d.from_masked) + ' → <b>' + esc(d.to_masked) + '</b>' },
          { t: '为什么要确认', html: '这是游戏目录里的文件，不是启动器自己的。' +
              '换完<b>下次启动游戏</b>会登录另一个账号，成绩、订阅都会跟着换。' },
          { t: '本地成绩会怎么处理', html: '切之前先把当前 <code>best.json / plays.json</code> 收进这张卡的目录，' +
              '再把目标卡的成绩激活出来。<b>只复制，不删</b>。' }
        ]
      }).then(function (go) {
        if (!go) return;
        postJson('/api/card/switch', { id: id, confirm: true }).then(function (r) {
          if (r && r.ok) {
            var sc = r.scores || {};
            var note = [];
            if (sc['best.json'] === 'activated') note.push('成绩已切换');
            else if (sc['best.json'] === 'missing') note.push('这张卡还没有成绩存档');
            toastMessage('卡号已换成 ' + r.masked +
              (note.length ? ' · ' + note.join('，') : '') +
              '（' + (r.restart || '下次启动生效') + '）');
            loadCardInfo();
          } else {
            toastMessage('写入失败：' + ((r && r.error) || '未知'));
          }
        });
      });
    });
  }

  function wireCardActions() {
    var box = document.getElementById('cardCard');
    if (!box || box.getAttribute('data-wired')) return;
    box.setAttribute('data-wired', '1');
    box.addEventListener('click', function (e) {
      var b = e.target.closest ? e.target.closest('[data-card]') : null;
      if (!b) return;
      if (b.getAttribute('data-card') === 'manage') openCardManager();
    });
  }



  function openCardEditor(preset) {
    var old = document.getElementById('cskCardEdit');
    if (old && old.parentNode) old.parentNode.removeChild(old);
    var wrap = document.createElement('div');
    wrap.id = 'cskCardEdit';
    wrap.className = 'csk-consent';
    wrap.innerHTML =
      '<div class="cc-card" role="dialog" aria-modal="true">' +
        '<div class="cc-h">' + (preset ? '改卡号预设' : '新建卡号预设') + '</div>' +
        '<div class="cc-body">' +
          '<div class="cc-sec"><div class="cc-t">名称</div>' +
            '<div class="cc-d"><input id="ceName" class="sb-in" placeholder="例如：主力机台" value="' + esc(preset ? preset.name : '') + '"></div></div>' +
          '<div class="cc-sec"><div class="cc-t">卡号（20 位）</div>' +
            '<div class="cc-d"><input id="ceCard" class="sb-in" placeholder="20 位卡号" value=""></div></div>' +
          '<div class="cc-sec"><div class="cc-d">卡号就是 bin\\DEVICE\\aime.txt 里那串数字；不知道的话可以先「用当前卡号」存一份。</div></div>' +
        '</div>' +
        '<div class="cc-foot">' +
          '<button class="sm ghost" data-ce="cancel">取消</button>' +
          '<button class="sm pri" data-ce="ok">保存</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(wrap);
    var nameEl = document.getElementById('ceName');
    if (nameEl) nameEl.focus();
    wrap.addEventListener('click', function (e) {
      if (e.target === wrap) { wrap.parentNode.removeChild(wrap); return; }
      var b = e.target.closest ? e.target.closest('[data-ce]') : null;
      if (!b) return;
      if (b.getAttribute('data-ce') === 'cancel') { wrap.parentNode.removeChild(wrap); return; }
      var name = (document.getElementById('ceName') || {}).value || '';
      var card = ((document.getElementById('ceCard') || {}).value || '').trim();
      if (!/^[0-9A-Za-z]{20}$/.test(card)) { toastMessage('卡号必须是 20 位数字或字母'); return; }
      postJson('/api/card/save', { id: preset ? preset.id : '', name: name, card: card }).then(function (d) {
        if (d && d.ok) {
          toastMessage('已保存预设 ' + (d.masked || ''));
          wrap.parentNode.removeChild(wrap);
          loadCardInfo();
        } else {
          toastMessage('保存失败：' + ((d && d.error) || '未知'));
        }
      });
    });
  }

  /* 「显示最佳成绩」的说明跟着 hook 真实状态走；插件没在跑就说看不到。 */
  function paintHookHints(S) {
    var pl = (S || {}).plugin || {};
    var hooks = pl.hooks || null;
    var up = pl.plugin_up === true;
    var bestHint = document.getElementById('bestScoreHint');
    var modeHint = document.getElementById('scoreModeHint');
    if (bestHint) {
      if (!up || !hooks) bestHint.textContent = '游戏内 BEST（插件没在跑，看不到 hook 状态）';
      else bestHint.textContent = hooks.best_score
        ? '游戏内 BEST（best_score hook 已装上，用的是游戏里的值）'
        : '游戏内 BEST（best_score hook 没装上 → 退回本地成绩表）';
    }
  }

  function paintDataCards() {
    var S = READY_ST.settings;
    if (!S || !S.ok) return;
    if (!ensureDataCards()) return;
    DATA_ACTIONS = [];
    var byName = {}, byDir = {};
    (S.files || []).forEach(function (f) { byName[f.name] = f; });
    (S.dirs || []).forEach(function (d) { byDir[d.name] = d; });

    // 每项两行：上排 名字 · 状态 ·（右侧按钮），下排整行写"它是什么"。
    // 说明统一成三段：这是什么 · 从哪来/谁在维护 · 什么时候动的。
    function drow(name, state, ok, desc, actHtml, id) {
      var cls = ok === null ? '' : (ok ? ' ok' : ' bad');
      return '<div class="ditem"' + (id ? (' id="' + id + '"') : '') + '><div class="dtop">' +
             '<span class="dn">' + esc(name) + '</span>' +
             '<span class="ds' + cls + '">' + esc(state) + '</span>' +
             '<span class="dact">' + (actHtml || '') + '</span>' +
             '</div><div class="dd">' + esc(desc || '') + '</div></div>';
    }

    // 「登录凭据」只能问 /api/dm/status：以前拿 files[] 里 auth.txt 是否存在判断，
  // 但那是 <data>\auth.txt（游戏数据目录），真实凭据在 %LOCALAPPDATA%\ChunithmStreamkit\auth.txt，
  // 所以明明登录了页面也一直显示「未登录」。
  function refreshAuthRow() {
    if (!document.getElementById('dcAuth')) return;   // 不在仪表盘就别打接口
    getJson('/api/dm/status').then(function (d) {
      var row = document.getElementById('dcAuth');
      if (!row || !d || !d.ok) return;
      var st = row.querySelector('.ds');
      if (!st) return;
      var bili = !!(d.bili && d.bili.logged_in);
      var tw = !!(d.twitch && (d.twitch.authed || d.twitch.oauth_set));
      var txt = '未登录', ok = false;
      if (bili && tw) { txt = '已登录 · B站 + Twitch'; ok = true; }
      else if (bili) { txt = '已登录 · B站'; ok = true; }
      else if (tw) { txt = '已登录 · Twitch'; ok = true; }
      st.textContent = txt;
      st.className = 'ds' + (ok ? ' ok' : ' bad');
    }).catch(function () {});
  }

  function entries(f) {
      return (f && typeof f.entries === 'number' && f.entries >= 0) ? f.entries : null;
    }

    function when(f) {
      var t = f && f.mtime ? fmtTime(f.mtime) : '';
      return t ? (' · ' + t + ' 更新') : '';
    }

    // 曲库状态 = 本地有多少首 + 和游戏目录对不对得上（只数文件，不解析）
    var sdb = S.songdb || {};
    function dbState() {
      if (!dbF.exists) return '未载入';
      var mine = (dbN != null ? dbN : (sdb.tsv_songs | 0));
      if (sdb.game_songs < 0 || sdb.tsv_songs < 0) return '已载入 ' + mine + ' 首';
      if (sdb.in_sync) return '已载入 ' + mine + ' 首 · 与游戏一致';
      if (sdb.diff > 0) return '已载入 ' + mine + ' 首 · 少 ' + sdb.diff + ' 首';
      return '已载入 ' + mine + ' 首 · 多 ' + (0 - sdb.diff) + ' 首';
    }
    function dbSyncNote() {
      if (sdb.game_songs < 0 || sdb.tsv_songs < 0) return '';
      if (!dbF.exists) return ' · 游戏目录里有 ' + sdb.game_songs + ' 首，点「同步」收录进来';
      if (sdb.in_sync) return ' · 和游戏目录里的 ' + sdb.game_songs + ' 首对得上';
      if (sdb.diff > 0) return ' · 游戏目录现在有 ' + sdb.game_songs + ' 首，本地少了 ' +
        sdb.diff + ' 首，点「同步」补齐';
      return ' · 本地比游戏目录多 ' + (0 - sdb.diff) + ' 首（游戏那边可能删过）';
    }

    var song = document.getElementById('dcSong');
    if (song) {
      var dbF = byName['music_db.tsv'] || {};
      var alF = byName['music_alias.tsv'] || {};
      var acF = byName['music_alias_cache.tsv'] || {};
      var cache = byDir.cache || {};
      var dbN = entries(dbF), alN = entries(alF), acN = entries(acF);
      song.innerHTML =
        drow('曲库',
          dbState(),
          dbF.exists === true,
          '游戏里所有歌曲的名册，曲名 / 难度 / 分类都在这。' +
            '来源：游戏目录里每首歌的 Music.xml 解析出来的。' + dbSyncNote(),
          dataAct('查询', { search: true }) +
            dataAct('同步', { sync: true }) +
            dataAct('打开文件夹', { open: dirOf(dbF.path) })) +
        drow('别名表',
          (alF.exists ? (alN != null ? alN : '?') : '0') + ' 条本地' +
            (acF.exists ? (' + ' + (acN != null ? acN : '?') + ' 条在线') : ''),
          alF.exists === true || acF.exists === true,
          '搜索用的歌名别名（英文名、简写、罗马音都靠它）。' +
            '来源：落雪 lxns（maimai.lxns.net）。随包只带十几条常用种子，' +
            '完整那份点「更新」拉一次（游戏运行时每 6 小时也会自动同步）。' +
            (acF.exists ? ('上次 ' + fmtTime(acF.mtime)) : '还没同步过'),
          dataAct('更新', { aliasSync: true }) +
            (alF.exists || acF.exists ? dataAct('打开文件夹', { open: dirOf(alF.path || acF.path) }) : '')) +
        drow('封面缓存',
          (cache.exists ? ((cache.count | 0) + ' 个文件 · ' + fmtBytes(cache.bytes)) : '没有缓存') +
            ' ／ 上限 ' + ((cache.limit_mb | 0) > 0 ? ((cache.limit_mb | 0) + ' MB') : '不限'),
          cache.exists === true,
          '歌曲封面的本地副本，叠层靠它快速显示。来源：看过的封面自动存下来，不是下载的整包。' +
            '超过上限会自动删最久没动过的；也可以手动清。',
          dataAct('打开文件夹', { open: cache.path }) +
            dataAct('上限', { cacheLimit: true }) +
            (cache.exists ? dataAct('清理', { purge: 'cache' }) : ''));
    }
    var where = document.getElementById('dcWhere');
    if (where) {
      var dpath = (S.paths || {}).data || '';
      where.innerHTML = dpath
        ? '以上都在 <code>' + esc(dpath) + '</code> ' + dataAct('打开数据目录', { open: dpath })
        : '';
    }

    var score = document.getElementById('dcScore');
    if (score) {
      var bestF = byName['best.json'] || {};
      var playsF = byName['plays.json'] || {};
      var bestN = entries(bestF), playsN = entries(playsF);
      score.innerHTML =
        drow('导入的成绩',
          bestF.exists ? ((bestN != null ? bestN : '—') + ' 首') : '还没导入',
          bestF.exists === true,
          '你从私服导出的最好成绩，叠层的 Best / 评级靠它显示。' +
            '来源：tools/export_to_best.py 导出的 best.json。' + when(bestF),
          dataAct('导入', { importBest: true }) +
            dataAct('打开文件夹', { open: dirOf(bestF.path) })) +
        drow('本机记录',
          playsF.exists ? ((playsN != null ? playsN : '—') + ' 首') : '还没有',
          playsF.exists === true,
          '每局打完自动记一次，记的是最高分和玩了几次。' +
            '来源：插件自己写，不用你管。' + when(playsF),
          dataAct('合并到成绩', { mergeLocal: true })) +
        // 实验性入口：只做一个不起眼的小字链接，不占行、不占按钮位；
        // 点开的第一屏是风险和「不成熟」说明，勾选 + 二次确认后才出表单
        drow('成绩归属', '', null,
          '当前激活的是哪个账号的成绩。切换账号会重写 best.json（旧文件留 .bak），并且 plays 也按账号分开。',
          '<span id="dcScoreAcct" class="ds">读取中…</span>') +
        '<div class="sf-entry">' +
          dataLink('实验性功能：从私服抓取成绩（不成熟，点开先看风险）', { scoreFetch: true }) +
        '</div>';
    }

    getJson('/api/score/account').then(function (d) {
      var el = document.getElementById('dcScoreAcct');
      if (!el) return;
      if (!d || !d.ok || !d.active) { el.textContent = '未设置（本机不分账号）'; return; }
      el.textContent = d.active + ' · ' + (d.count | 0) + ' 首 · ' + (d.at || '');
      if (d.plugin_account && d.plugin_account !== d.active)
        el.textContent += '（插件当前用的是 ' + d.plugin_account + '）';
    }).catch(function () {});

    // 「显示 xx」开关的现状（后端已经把默认值算进去了）
    var uf = S.uiflags || { total: [], off: [] };
    var FLAG_CN = {
      songinfo: '歌曲信息', jacket: '封面', best: '最佳成绩', diffbar: '难度条',
      rank: '评级', badge: '徽章', scorecard: '分数卡', judgecard: '判定卡', queue: '点歌队列'
    };
    function flagsOff() {
      return (uf.off || []).map(function (k) { return FLAG_CN[k] || k; });
    }
    function flagsState() {
      var n = (uf.total || []).length;
      var offN = (uf.off || []).length;
      return n + ' 个开关' + (offN ? (' · 关了 ' + offN + ' 个') : ' · 全开');
    }

    var live = document.getElementById('dcLive');
    if (live) {
      var qF = byName['songrequest.tsv'] || {};
      var flagF = byName['ui-flags.json'] || {};
      var qN = entries(qF);
      live.innerHTML =
        drow('登录凭据',
          '检查中…', null,
          'B 站 / Twitch 的登录令牌，发弹幕、收弹幕要用。' +
            '来源：扫码登录后自动保存到启动器自己的数据目录（%LOCALAPPDATA%\\ChunithmStreamkit\\auth.txt），界面永远不显示内容。',
          '', 'dcAuth') +
        drow('点歌队列',
          qF.exists ? ((qN != null ? qN : '—') + ' 首在排队') : '队列为空',
          qF.exists === true,
          '观众点歌排的队，主播开点歌时才有。' +
            '来源：插件自己写。' + when(qF),
          qF.exists ? dataAct('清空', { reset: 'songrequest' }) : '') +
        drow('显示开关',
          flagsState(),
          (flagsOff().length === 0),
          '叠层里那排「显示 xx」开关：歌曲信息 / 封面 / 最佳成绩 / 难度条 / 评级 / 徽章 / 分数卡 / 判定卡 / 点歌队列。' +
            '关掉哪个，叠层里那块就不显示；OBS 读的是同一份，所以两边一致。' +
            (flagsOff().length ? ('目前关着：' + flagsOff().join('、')) : '目前全开。') +
            when(flagF),
          flagF.exists ? dataAct('全部打开', { reset: 'uiflags' }) : '');
    }
    refreshAuthRow();
    // 登录是后来发生的（扫码）也要能自己变过来，别要求用户刷新页面
    if (!window.__dcAuthTimer) window.__dcAuthTimer = setInterval(refreshAuthRow, 8000);
    wireDataActions();
  }

  /* 取证：开关的 class 真的变化时记一行（不变就不该有动画，也就不会"闪"） */
  function noteSw(id, on) {
    try {
      var el = document.getElementById(id);
      if (!el) return;
      var had = el.classList.contains('on');
      if (had !== !!on) post({ cmd: 'log', msg: 'sw ' + id + ' ' + had + ' -> ' + !!on });
    } catch (e) {}
  }

  function fmtAsiTime(ms) {
    if (!ms) return '—';
    var d = new Date(ms), p = function (n) { return (n < 10 ? '0' : '') + n; };
    return p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
  }

  function paintSettings() {
    var S = READY_ST.settings;
    if (!S || !S.ok) return;
    var view = settingsView(S);
    var d = view.doctor;
    var plan = view.plan;
    var st = view.st;
    var hints = d.loader_hints || [];
    var hasGame = hints.indexOf('chusanApp.exe') >= 0;
    var inst = d.installed || null;

    // ① 游戏目录
    var gp = document.getElementById('stGamePath');
    if (gp && document.activeElement !== gp) gp.value = d.game_bin || '';
    var gn = document.getElementById('stGameNote');
    if (gn) {
      gn.textContent = hasGame
        ? '检测到 chusanApp.exe；改目录后点右边「使用这个目录」立即生效。'
        : '这个目录里没有 chusanApp.exe，选到游戏的 bin 目录。';
      stCls(gn, hasGame ? 'st-ok' : 'st-bad');
    }

    // ② 插件文件：版本 + 安装台账合并成一行（都在回答"装的是哪一份"）
    var files = document.getElementById('stFiles');
    if (files) {
      var web = st.web_files || 0;
      var asi = (S && S.plugin && S.plugin.asi_installed) || null;
      var pv = (S && S.plugin && S.plugin.version) || '';
      var ver = d.update_available === true ? '发布包有更新'
        : (asi ? ('asi ' + (asi.sha12 || '?') + ' · ' + fmtAsiTime(asi.mtime))
                : (d.asi ? '已装 · 判不出' : '未安装'));
      if (pv) ver = pv + ' · ' + ver;
      // 时间已经在 asi 那段（fmtAsiTime），这里不再重复一个 toLocaleString 的时间戳
      var origin = inst
        ? (' · 启动器装的 ' + inst.files + ' 个文件')
        : (d.asi ? ' · 手铺的，启动器不知道版本' : '');
      files.innerHTML =
        kv(!!d.asi, 'chunithm_streamkit.asi', d.asi ? '在 bin 根目录' : '缺失') +
        kv(!!d.loader, 'ASI loader', d.loader ? 'chusanhook / segatools 就绪' : '没找到 loader') +
        kv(web > 0, 'web\\ 叠层页面', web ? (web + ' 个文件') : '未检测') +
        '<div class="kv ' + (d.asi ? (d.update_available === true ? 'warn' : 'ok') : 'bad') + '">' +
          '<span class="k">已装版本</span>' +
          '<span class="v">' + esc(ver + origin) + '</span>' +
          '<span class="mark">' + (d.asi ? (d.update_available === true ? '!' : '\u2713') : '!') + '</span>' +
        '</div>';
    }

    // 迁移遗留数据：按钮在「插件文件」卡底部，有东西时才出现
    var mrow = document.getElementById('stMigrateRow');
    if (mrow) mrow.hidden = !d.legacy_state;
    var mp = document.getElementById('stMigratePath');
    if (mp) mp.textContent = d.legacy_state || '';
    var mvb = document.getElementById('stDataMigrate');
    var mvr = document.getElementById('stDataRow');
    if (mvb) mvb.hidden = !d.data_in_game_dir;
    if (mvr) mvr.hidden = !d.data_in_game_dir;
  }



  function refreshReady() {
    return Promise.all([
      getJson('/api/plugin/doctor').catch(function () { return null; }),
      getJson('/api/status').catch(function () { return null; }),
      getJson('/api/plugin/install').catch(function () { return null; }),
      getJson('/api/settings').catch(function () { return null; })
    ]).then(function (r) {
      READY_ST.doctor = r[0];
      READY_ST.status = r[1];
      READY_ST.plan = r[2];
      READY_ST.settings = r[3];
      tbReadyEl();
      paintReadyPanel();
      try {
        paintSettings();
        paintHookHints(READY_ST.settings);
        ensureDisplaySlim();
        ensureSegatoolsSlim();

        paintDataCards();
        loadCardInfo();
      } catch (err) {
        Log2('refreshReady paint failed: ' + (err && err.message));
      }
    }).catch(function (e) { Log2('refreshReady failed: ' + (e && e.message)); });
  }

  /* ---------------- 启动 ---------------- */
  document.addEventListener('DOMContentLoaded', function () {});
  // 设计稿自己在异步填充完下拉后会再调一次 __cskUiLoad()，把 localStorage 里的旧开关状态
  // 重新盖回来（会覆盖我们按 ini 画的状态）。包一层：它恢复完，我们再按 ini 画一遍。
  (function hookUiLoad() {
    var orig = window.__cskUiLoad;
    window.__cskUiLoad = function () {
      try { if (typeof orig === 'function') orig.apply(this, arguments); } catch (e) {}
      repaintFromIni();
    };
  })();

  /// 计分板右栏：分组可折叠（点标题折起来），状态记 localStorage。
  /// 那一栏十几个开关，滚一屏才找得到目标；折叠后一屏能看全。
  function wireGroupCollapse() {
    var groups = document.querySelectorAll('#gBoard .cgroup');
    if (!groups.length) return;
    [].forEach.call(groups, function (g) {
      var head = g.querySelector(':scope > .cgh');
      if (!head || head.__cskCol) return;
      head.__cskCol = 1;
      var key = 'csk.grp.' + (head.textContent || '').replace(/\s+/g, '').slice(0, 14);
      try { if (localStorage.getItem(key) === '0') g.classList.add('collapsed'); } catch (e) {}
      head.setAttribute('title', '点击折叠 / 展开');
      head.addEventListener('click', function (ev) {
        if (ev.target.closest && ev.target.closest('.sw,button,input,select,label')) return;
        g.classList.toggle('collapsed');
        try { localStorage.setItem(key, g.classList.contains('collapsed') ? '0' : '1'); } catch (e2) {}
      });
    });
  }

  window.addEventListener('load', function () {
    safeInit('wireLaunch', wireLaunch);
    safeInit('wireGroupCollapse', wireGroupCollapse);
    window.addEventListener('resize', fitQueueEmbed);
    // 点歌卡页面自己报高度（展开详情、删除、空态都会变），预览框跟着长
    window.addEventListener('message', function (e) {
      var d = e.data;
      if (!d) return;
      if (d.csk === 'preview-height' && d.mode === 'board') {
        var bw = document.querySelector('#pvw');
        var bf = bw && bw.querySelector('iframe');
        if (!bf || !d.h) return;
        var w0 = d.w || 570, h0 = d.h;
        // 同源时直接量页面本身（postMessage 的值可能是布局变化前的）
        try {
          var dd = bf.contentDocument;
          if (dd && dd.documentElement) {
            var w1 = dd.documentElement.scrollWidth, h1 = dd.documentElement.scrollHeight;
            if (w1 > 100 && h1 > 100) { w0 = w1; h0 = h1; }
          }
        } catch (e) {}
        // 按可视区域 contain：宽和高都装得下，不滚动也能看到底
        var availW = bw.clientWidth || 400;
        var availH = bw.clientHeight || 600;
        var s0 = Math.min(availW / w0, availH / h0);
        bf.style.width = w0 + 'px';
        bf.style.height = d.h + 'px';
        bf.style.position = 'relative';
        bf.style.left = '0';
        bf.style.top = '0';
        bf.style.transform = 'scale(' + s0 + ')';
        bf.style.transformOrigin = '0 0';
        return;
      }
      if (d.csk !== 'queue-height' || !d.h || d.h < 8) return;   // 只挡 0/加载中
      var q = document.querySelector('#pg-live .qprev');
      if (!q) return;
      var fr = q.querySelector('iframe');
      if (!fr) return;
      fr.style.height = d.h + 'px';
      q.style.height = 'auto';
      QSCALE = (q.clientWidth - 20) / 532;
      fr.style.zoom = QSCALE;
    });
    // 三个预览框都加上缩放/拖动（皮肤页那个自己有一套，不重复装）
    safeInit('ensurePannables', ensurePannables);
    safeInit('probeLocalDemo', probeLocalDemo);
    safeInit('initFeatureSwitches', initFeatureSwitches);
    safeInit('initIniSwitches', initIniSwitches);
    safeInit('loadPluginConfig', loadPluginConfig);
    safeInit('loadBest', loadBest);
    safeInit('initBootDisplay', initBootDisplay);
    safeInit('initUiFlags', initUiFlags);
    safeInit('initPluginInstall', initPluginInstall);
    safeInit('wirePreviewSuspend', wirePreviewSuspend);
    safeInit('syncMascot', function () { syncMascot(true); });
    // 配置在启动时就拉一份：自检、锁定判断、标题栏指示灯都读它，别等用户点进「插件设置」
    safeInit('loadPluginConfig', function () { loadPluginConfig(); });

    // 皮肤页预览工具栏补上「复制 / 刷新」，和另外三块预览一致（演示是这页独有的，留着）
    safeInit('wireSkinPreview', function () {
      var cp = document.getElementById('skCopy');
      var rf = document.getElementById('skRefresh');
      function skinUrlNow() {
        var box = document.querySelector('#bigPrev iframe');
        var inp = document.getElementById('skinUrl');
        var u = (box && box.getAttribute('src')) || (inp && inp.value) || '';
        if (!u) return '';
        if (u.charAt(0) === '/') u = location.origin + u;
        return u;
      }
      if (cp) cp.onclick = function () {
        var u = skinUrlNow();
        if (!u) { toast('预览还没加载完'); return; }
        try {
          navigator.clipboard.writeText(u).then(function () { toast('已复制预览地址'); },
                                                function () { toast(u); });
        } catch (e) { toast(u); }
      };
      var uc = document.getElementById('skUrlCopy');
      if (uc) uc.onclick = function () {
        var inp = document.getElementById('skinUrl');
        var u = (inp && inp.value) || '';
        if (!u) { toast('还没有地址'); return; }
        try {
          navigator.clipboard.writeText(u).then(function () { toast('已复制'); },
                                                function () { inp.select(); toast('复制被拒，已选中 · Ctrl+C'); });
        } catch (e) { inp.select(); toast('复制被拒，已选中 · Ctrl+C'); }
      };
      if (rf) rf.onclick = function () {
        var f = document.querySelector('#bigPrev iframe');
        if (!f) return;
        var src = f.getAttribute('src') || f.dataset.src || '';
        if (!src) return;
        f.setAttribute('src', 'about:blank');
        setTimeout(function () { f.setAttribute('src', src); }, 80);
        toast('已刷新预览');
      };
    });
    // 兜底：晚到的 localStorage 恢复/异步填充不再覆盖 ini 真值
    setTimeout(function () { safeInit('repaintFromIni@700', repaintFromIni); }, 700);
    setTimeout(function () { safeInit('repaintFromIni@1800', repaintFromIni); }, 1800);
    safeInit('poll', poll);
    setInterval(poll, 4000);          // 以前 2s：面板 40 次/分钟，插件离线时每次都要等 700ms
    setTimeout(function () { safeInit('fixFrames@800', fixFrames); }, 800);
    // 以前是「任意点击 → 400ms 后 fixFrames」。而 fixFrames 处理弹幕预览时是无条件
    // setAttribute('src')，浏览器把同值赋值也当一次导航 → 点一下卡片标题预览就白一下重载。
    // 现在只在真的换页（点左侧导航）时才重绑。
    document.addEventListener('click', function (e) {
      var rail = e.target && e.target.closest ? e.target.closest('.rail-item') : null;
      if (rail) {
        // 换页后重绑预览 + 重排直播页两张卡（别的页 clientWidth=0 会自己 return）
        afterLayout(function () {
          fixFrames();
          fitQueueEmbed();
        });
      }
    }, true);
  });

  // 锁定态：拦截点击，别让设计稿的通用 data-sw 绑定把开关翻过去
  // （翻了不会写 ini，但画面和真值会对不上，看着像"点了没反应"）
  // 页面里的异常要能被看到（否则一处抛错，后面所有初始化都静默不执行）
  window.addEventListener('error', function (e) {
    try {
      post({ cmd: 'log', msg: 'JS ERROR ' + (e.message || '') + ' @' + (e.filename || '') + ':' + (e.lineno || 0) });
    } catch (err) {}
  });
  window.addEventListener('unhandledrejection', function (e) {
    try { post({ cmd: 'log', msg: 'JS REJECT ' + (e.reason && e.reason.message ? e.reason.message : e.reason) }); } catch (err) {}
  });

  window.__cskGuard = { blocked: 0, allowed: 0, last: '' };

  document.addEventListener('click', function (e) {
    var sw = e.target && e.target.closest ? e.target.closest('.sw') : null;
    if (!sw) return;
    if (ALWAYS_CLICKABLE[sw.id]) { window.__cskGuard.allowed++; return; }
    var box = sw.closest('.locked');
    if (!box) { window.__cskGuard.allowed++; return; }
    window.__cskGuard.blocked++;
    window.__cskGuard.last = (sw.id || sw.className) + ' in ' + (box.id || box.className);
    e.stopPropagation();
    e.preventDefault();
    toastMessage(box.title || sw.title || '先启用上级开关');
  }, true);

  // F12 打开开发者工具（仅调试用）
  document.addEventListener('keydown', function (e) {
    if (e.key === 'F12') { e.preventDefault(); post({ cmd: 'devtools' }); }
  });

  // 自检深链：?page=N 切页；&open=sg|display 打开对应弹窗。
  // 独立重试：不依赖 refreshReady 是否已经跑过。
  (function () {
    var q = location.search;
    var pm = /[?&]page=(\d+)/.exec(q);
    var om = /[?&]open=(sg|display)/.exec(q);
    if (!pm && !om) return;
    var tries = 0;
    var timer = setInterval(function () {
      tries++;
      var ready = typeof window.gotoPage === 'function' && document.getElementById('pg-settings');
      if (ready) {
        if (pm) window.gotoPage(parseInt(pm[1], 10));
        if (om) {
          setTimeout(function () {
            if (om[1] === 'sg') openSegatoolsModal();
            else openDisplayModal();
          }, 500);
        }
        clearInterval(timer);
        return;
      }
      if (tries > 40) clearInterval(timer);
    }, 150);
  })();
})();
