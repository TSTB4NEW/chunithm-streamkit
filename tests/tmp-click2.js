function dbg(t) {
  var d = document.getElementById('dbgBox');
  if (!d) { d = document.createElement('div'); d.id = 'dbgBox';
    d.style.cssText = 'position:fixed;z-index:99999;left:0;top:0;background:#000;color:#0f0;font:13px monospace;padding:8px;white-space:pre';
    document.body.appendChild(d); }
  d.textContent += t + '\n';
}
setTimeout(function () {
  var btns = [].slice.call(document.querySelectorAll('[data-dact]'));
  var b = btns.filter(function (x) { return (x.textContent || '').trim() === '清理'; })[0];
  dbg('btn=' + (b ? 1 : 0) + ' total=' + btns.length);
  if (b) { try { b.click(); } catch (e) { dbg('err ' + e.message); } }
  setTimeout(function () { dbg('confirm=' + (document.getElementById('cskConsent') ? 1 : 0)); }, 1800);
}, 2600);
