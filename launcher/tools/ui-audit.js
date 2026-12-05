/* 界面自检脚本：check-ui.py 通过 --jsfile= 注入。
   等 ini 加载完 → window.__cskAudit() → 结果写 launcher.log（UI_AUDIT / UI_PROBE / UI_MASTER）。 */
(function () {
  var deadline = Date.now() + 4000;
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
      lockEl.click();
      setTimeout(function () {
        report('UI_PROBE', {
          sel: lockEl.id || lockEl.className,
          before: lb,
          after: isOn(lockEl),
          locked: true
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
        master.click();
        setTimeout(function () {
          report('UI_MASTER', {
            inLocked: true, before: mb, after: isOn(master),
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
