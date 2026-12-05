# -*- coding: utf-8 -*-
root = r"X:\AI\DSH\chunithm tools\chunithm-streamkit"

# CSS
c = root + r"\launcher\ui-shell\app.css"
css = open(c, encoding="utf-8").read()
css += """
/* \u5f39\u5e55\u5e73\u53f0\u5361\uff1a\u72b6\u6001\u884c\uff08\u70b9 + \u6807\u7b7e + \u503c + \u64cd\u4f5c\uff09\uff0c\u70b9\u7684\u989c\u8272\u5c31\u662f\u771f\u5b9e\u72b6\u6001 */
html.app .dm-row { display: flex; align-items: center; gap: 8px; padding: 7px 2px; min-height: 34px; }
html.app .dm-row + .dm-row { border-top: 1px solid rgba(0,0,0,.05); }
html.app .dm-dot { flex: 0 0 8px; width: 8px; height: 8px; border-radius: 50%; background: #c9ccd4; }
html.app .dm-dot.on  { background: #23a55a; box-shadow: 0 0 0 3px rgba(35,165,90,.16); }
html.app .dm-dot.warn{ background: #e0a516; box-shadow: 0 0 0 3px rgba(224,165,22,.16); }
html.app .dm-dot.off { background: #d24a4a; box-shadow: 0 0 0 3px rgba(210,74,74,.14); }
html.app .dm-k { flex: 0 0 34px; font-size: 12.5px; font-weight: 700; color: #3a3a42; }
html.app .dm-v { flex: 1 1 auto; min-width: 0; font-size: 12px; color: #6b6b75;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
html.app .dm-row input { flex: 0 0 150px; }
html.app .dm-row input[readonly] { background: #f6f7f9; color: #8b8b95; }
html.app .dm-qr { margin: 6px 0 2px; width: 104px; height: 104px; border: 1px solid #e7e7ec;
  border-radius: 10px; display: grid; place-items: center; background: #fff; overflow: hidden; }
html.app .dm-qr[hidden] { display: none; }
html.app .dm-qr img { width: 96px; height: 96px; display: block; }
html.app .dm-adv { margin-top: 8px; }
html.app .dm-adv summary { font-size: 12px; color: #7a7d86; cursor: pointer; }
"""
open(c, "w", encoding="utf-8", newline="\n").write(css)

# JS\uff1a\u91cd\u5199\u72b6\u6001\u7ed8\u5236 + 4 \u4e2a\u6309\u94ae
j = root + r"\launcher\ui-shell\app.js"
s = open(j, encoding="utf-8").read()
start = s.index("  function paintDmStatus() {")
end = s.index("  /* ---------------- \u767b\u5f55\u5f15\u5bfc")
new = """  function paintDmStatus() {
    getJson('/api/dm/status').then(function (d) {
      if (!d || !d.ok) return;
      var b = d.bili || {}, tw = d.twitch || {};
      function set(dotId, textId, state, text) {
        var dot = document.getElementById(dotId);
        var el = document.getElementById(textId);
        if (dot) dot.className = 'dm-dot' + (state ? ' ' + state : '');
        if (el) el.textContent = text;
      }
      // B \u7ad9
      set('biliConnDot', 'biliConnText', b.online ? 'on' : 'off',
          b.online ? ('\u5df2\u8fde\u63a5 \u00b7 \u623f\u95f4 ' + b.room) : '\u672a\u8fde\u63a5');
      set('biliAccDot', 'biliAccText', b.logged_in ? 'on' : (b.online ? 'warn' : 'off'),
          b.logged_in ? ('\u5df2\u767b\u5f55 \u00b7 uid ' + (b.uid || '?')) : '\u672a\u767b\u5f55\uff08\u533f\u540d\uff0c\u6635\u79f0\u6253\u7801\uff09');
      set('biliSendDot', 'biliSendText', b.logged_in ? 'on' : 'warn',
          b.logged_in ? '\u53ef\u7528' : '\u9700\u767b\u5f55');
      var roomIn = document.getElementById('biliRoom');
      if (roomIn) {
        if (b.online && b.room) roomIn.value = String(b.room);
        roomIn.readOnly = !!b.online;
      }
      // Twitch
      var canSend = !!(tw.authed && tw.oauth_set);
      set('twConnDot', 'twConnText', tw.joined ? 'on' : 'off',
          tw.joined ? ('\u5df2\u8fde\u63a5' + (tw.channel ? ' \u00b7 #' + tw.channel : '')) : '\u672a\u8fde\u63a5');
      set('twAccDot', 'twAccText', canSend ? 'on' : (tw.joined ? 'warn' : 'off'),
          canSend ? '\u5df2\u767b\u5f55' : (tw.joined ? '\u533f\u540d\uff08\u53ea\u80fd\u6536\uff09' : '\u672a\u8fde\u63a5'));
      set('twSendDot', 'twSendText', canSend ? 'on' : 'warn', canSend ? '\u53ef\u7528' : '\u4e0d\u80fd\u53d1');
      var chIn = document.getElementById('twChannel');
      if (chIn) {
        if (tw.channel) chIn.value = tw.channel;
        chIn.readOnly = !!tw.joined;
      }
    }).catch(function () {});
  }

  function bindDmActions() {
    function save(key, inputId) {
      var inp = document.getElementById(inputId);
      if (!inp) return;
      var v = (inp.value || '').trim();
      if (!v) { toastMessage('\u5148\u586b\u5185\u5bb9'); return; }
      var ch = {}; ch[key] = v;
      postJson('/api/plugin/config', { changes: ch }).then(function (r) {
        if (r && r.ok) { toastMessage('\u5df2\u4fdd\u5b58\uff0c\u91cd\u8fde\u4e2d'); postJson('/api/dm/reload', {}).then(paintDmStatus); }
        else toastMessage((r && r.error) || '\u4fdd\u5b58\u5931\u8d25');
      });
    }
    var bs = document.getElementById('biliSave');
    if (bs && !bs.dataset.csk) { bs.dataset.csk = '1'; bs.addEventListener('click', function (e) { e.preventDefault(); save('danmaku.room_id', 'biliRoom'); }, true); }
    var ts = document.getElementById('twSave');
    if (ts && !ts.dataset.csk) { ts.dataset.csk = '1'; ts.addEventListener('click', function (e) { e.preventDefault(); save('twitch.channel', 'twChannel'); }, true); }
    var ta = document.getElementById('twApply');
    if (ta && !ta.dataset.csk) {
      ta.dataset.csk = '1';
      ta.addEventListener('click', function (e) {
        e.preventDefault();
        var t = (document.getElementById('twToken') || {}).value || '';
        if (!t.trim()) { toastMessage('\u5148\u7c98 token'); return; }
        postJson('/api/plugin/config', { changes: { 'twitch.oauth': t.trim() } }).then(function (r) {
          if (r && r.ok) { toastMessage('\u5df2\u4fdd\u5b58\uff0c\u91cd\u8fde\u4e2d'); postJson('/api/dm/reload', {}).then(paintDmStatus); }
          else toastMessage('\u4fdd\u5b58\u5931\u8d25');
        });
      }, true);
    }
  }

""" + end
s = s[:start] + new + s[end + len("  /* ---------------- \u767b\u5f55\u5f15\u5bfc"):]
# \u8865\u56de\u88ab\u5207\u6389\u7684\u6ce8\u91ca\u5934
s = s.replace("  function bindLoginHints() {", "  /* ---------------- \u767b\u5f55\u5f15\u5bfc\uff1a\u626b\u7801 + \u6e05\u7406 ---------------- */\n  function bindLoginHints() {", 1)
s = s.replace("      paintDmStatus();\n      bindLoginHints();", "      paintDmStatus();\n      bindLoginHints();\n      bindDmActions();", 1)
open(j, "w", encoding="utf-8", newline="\n").write(s)
print("paint + actions rewritten")
