function dbg(t) {
  var d = document.getElementById('dbgBox');
  if (!d) { d = document.createElement('div'); d.id = 'dbgBox';
    d.style.cssText = 'position:fixed;z-index:99999;left:0;top:0;background:#000;color:#0f0;font:13px monospace;padding:8px;white-space:pre';
    document.body.appendChild(d); }
  d.textContent += t + '\n';
}
setTimeout(function () {
  try { if (typeof gotoPage === 'function') gotoPage(1); else dbg('no gotoPage'); }
  catch (e) { dbg('gotoPage err ' + e.message); }
  setTimeout(function () {
    var card = document.getElementById('cardCard');
    var btn = document.querySelector('#cardCard [data-card="manage"]');
    dbg('card=' + (card ? 1 : 0) + ' btn=' + (btn ? 1 : 0) + ' fn=' + (typeof openCardManager));
    if (btn) { try { btn.click(); } catch (e) { dbg('click err ' + e.message); } }
    setTimeout(function () {
      dbg('modal=' + (document.getElementById('cskCards') ? 1 : 0));
    }, 800);
  }, 1200);
}, 1200);
