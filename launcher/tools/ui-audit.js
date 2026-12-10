/* 界面自检脚本：check-ui.py 通过 --jsfile= 注入。
   等 ini 加载完 → window.__cskAudit() → 结果写 launcher.log（UI_AUDIT / UI_PROBE / UI_MASTER）。 */
(function () {
  // 4s 在「引导卡 + doctor 探 /diag」上线后偶尔不够（B 场景会多等一次 ini 写入），放宽到 9s
  var deadline = Date.now() + 14000;
  var done = false;

  function report(tag, obj) {
    try {
      window.chrome.webview.postMessage(JSON.stringify({ cmd: 'log', msg: tag + ' ' + JSON.stringify(obj) }));
    } catch (e) {}
  }
  function isOn(el) { return !!(el && el.classList.contains('on')); }

  function step() {
    if (done) return;
    if (typeof window.__cskAudit !== 'function') {
      if (Date.now() < deadline) return setTimeout(step, 100);
      report('UI_AUDIT', { ready: false, failures: ['app.js 没注入 __cskAudit'] });
      done = true;
      return;
    }
    // __cskAudit 在 app.js 中段就定义了，而拦截点击的 guard 在文件末尾注册。
    // 早于 guard 点下去，锁定态断言会随机失败（踩过两次），所以两个都就位再开始探。
    if (!window.__cskGuard) {
      if (Date.now() < deadline) return setTimeout(step, 100);
      report('UI_AUDIT', { ready: false, failures: ['点了也拦不住的窗口期：__cskGuard 没注册'] });
      done = true;
      return;
    }
    var a = window.__cskAudit();
    if (!a.ready) {
      if (Date.now() < deadline) return setTimeout(step, 100);
      report('UI_AUDIT', { ready: false, failures: ['ini 还没加载完'] });
      done = true;
      return;
    }
    done = true;
    report('UI_AUDIT', a);

    var master = document.getElementById('masterSw');

    // 探针 1：被锁的下级开关，点了不许翻（总闸除外）
    var lockEl = null;
    document.querySelectorAll('#pages .locked .sw').forEach(function (s) {
      if (!lockEl && s.id !== 'masterSw') lockEl = s;
    });
    if (lockEl) {
      var lb = isOn(lockEl);
      var gb = (window.__cskGuard && window.__cskGuard.blocked) || 0;
      var ga = (window.__cskGuard && window.__cskGuard.allowed) || 0;
      lockEl.click();
      setTimeout(function () {
        report('UI_PROBE', {
          sel: lockEl.id || lockEl.className,
          before: lb,
          after: isOn(lockEl),
          locked: true,
          blocked: ((window.__cskGuard && window.__cskGuard.blocked) || 0) - gb,
          allowed: ((window.__cskGuard && window.__cskGuard.allowed) || 0) - ga
        });
      }, 120);
    } else {
      report('UI_PROBE', { skipped: true });
    }

    // 探针 2：总闸本身在被锁容器里时，仍然必须能点（关掉还能开回来）
    if (master) {
      var inLocked = !!(master.closest && master.closest('.locked'));
      var mb = isOn(master);
      if (inLocked) {
        var gb2 = (window.__cskGuard && window.__cskGuard.blocked) || 0;
        var ga2 = (window.__cskGuard && window.__cskGuard.allowed) || 0;
        master.click();
        setTimeout(function () {
          report('UI_MASTER', {
            inLocked: true, before: mb, after: isOn(master),
            blocked: ((window.__cskGuard && window.__cskGuard.blocked) || 0) - gb2,
            allowed: ((window.__cskGuard && window.__cskGuard.allowed) || 0) - ga2,
            guard: window.__cskGuard || null
          });
        }, 700);
      } else {
        report('UI_MASTER', { inLocked: false, before: mb, after: mb });
      }
    }
  }

  step();
})();
