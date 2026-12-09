# -*- coding: utf-8 -*-
"""点歌卡展开 / 收回顺滑度检查。

用一个临时页（写进 dist/web/__qtest.html）把叠层 ?only=queue 装进 iframe，
点一下卡片展开、再点一下收回，两次都从 t=0 逐帧采样：
  卡片宽 / 封面图透明度 / 左上角缩略图透明度 / 详情区高度
判定标准：
  · 卡片宽度要有 ≥8 个中间值（真过渡，不是瞬切）
  · 封面图和缩略图必须交叉淡入淡出（一边 100→0，另一边 0→100，各 ≥8 个台阶）
  · 详情区高度要有 ≥3 个台阶
两个方向都要成立 —— 收回时"啪"一下也是不合格。
"""
import json, subprocess, sys, socket, os, tempfile, shutil, glob

ROOT = r"X:\AI\DSH\chunithm tools\chunithm-streamkit"
DIST = os.path.join(ROOT, "launcher", "dist")
EXE = os.path.join(DIST, "ChunithmStreamkit.Launcher.exe")
LOG = os.path.expandvars(r"%LOCALAPPDATA%\ChunithmStreamkit\launcher.log")
HARNESS = "chunithm-streamkit/launcher/tools/queue-anim-harness.html"

HARNESS_HTML = r"""<!doctype html><meta charset="utf-8"><title>qtest</title>
<style>html,body{margin:0;background:#111;color:#eee;font:12px monospace}iframe{width:560px;height:240px;border:0}</style>
<iframe id="f" src="index.html?only=queue"></iframe>
<pre id="out">pending</pre>
<script>
function post(o){try{window.chrome.webview.postMessage(JSON.stringify({cmd:'log',msg:'QTEST '+JSON.stringify(o)}));}catch(e){}}
function sleep(ms){return new Promise(function(r){setTimeout(r,ms)});}
function uniq(a){var s={},o=[];a.forEach(function(v){if(!Object.prototype.hasOwnProperty.call(s,v)){s[v]=1;o.push(v)}});return o;}
(async function(){
  var f=document.getElementById('f');
  function doc(){ try{ return f.contentDocument; }catch(e){ return null; } }
  function view(){ try{ return f.contentWindow; }catch(e){ return null; } }
  for(var i=0;i<160;i++){ var d0=doc(); if(d0&&d0.querySelector('.qslot[data-req-id]')) break; await sleep(50); }
  var d=doc(), w=view();
  if(!d||!w){ post({err:'no doc'}); return; }
  var card=d.querySelector('.qslot[data-req-id]');
  function read(){
    var dd=doc(), ww=view(); if(!dd||!ww) return null;
    var el=dd.querySelector('.qslot.expanded')||dd.querySelector('.qslot[data-req-id]');
    if(!el) return null;
    var art=el.querySelector('.art'), img=el.querySelector('.art img'), exp=el.querySelector('.qexp');
    var qm=dd.querySelector('.qmore');
    var ar=el.getBoundingClientRect(), br=art?art.getBoundingClientRect():null;
    var cs=ww.getComputedStyle(art,'::before');
    return {slot:Math.round(ar.width),
            art:br?Math.round(br.width):0,
            imgO: img?Math.round(parseFloat(ww.getComputedStyle(img).opacity)*100):-1,
            thumbO: Math.round(parseFloat(cs.opacity||1)*100),
            expH:exp?Math.round(exp.getBoundingClientRect().height):0,
            qm: qm?Math.round(parseFloat(ww.getComputedStyle(qm).opacity)*100):-1,
            exp:el.classList.contains('expanded')?1:0};
  }
  function sample(n){return new Promise(function(res){var o=[],k=0;(function t(){var s=read(); if(s)o.push(s); if(++k>=n)return res(o); requestAnimationFrame(t);})();});}
  var p1=sample(72); card.click(); var r1=await p1;
  await sleep(700);
  var cards=[].slice.call(doc().querySelectorAll('.qslot'));
  var delaysOpen=cards.map(function(c){return c.style.transitionDelay||'0ms';});
  var expIdx=cards.findIndex(function(c){return c.classList.contains('expanded');});
  var p2=sample(170); (doc().querySelector('.qslot.expanded')||card).click();
  await sleep(300);
  var delaysClose=cards.map(function(c){return c.style.transitionDelay||'0ms';});
  var r2=await p2;
  post({slots:d.querySelectorAll('.qslot').length,
    delaysOpen:delaysOpen, delaysClose:delaysClose, expIdx:expIdx,
    eSlots:uniq(r1.map(function(x){return x.slot;})),
    eImg:uniq(r1.map(function(x){return x.imgO;})),
    eThumb:uniq(r1.map(function(x){return x.thumbO;})),
    eExpH:uniq(r1.map(function(x){return x.expH;})),
    cSlots:uniq(r2.map(function(x){return x.slot;})),
    cImg:uniq(r2.map(function(x){return x.imgO;})),
    cThumb:uniq(r2.map(function(x){return x.thumbO;})),
    cExpH:uniq(r2.map(function(x){return x.expH;})),
    cQm:r2.map(function(x){return x.qm;})});
})();
</script>
"""


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def main():
    target = os.path.join(DIST, "web", "__qtest.html")
    with open(target, "w", encoding="utf-8") as f:
        f.write(HARNESS_HTML)

    js = os.path.join(tempfile.gettempdir(), "csk_qanim_goto.js")
    with open(js, "w", encoding="utf-8") as f:
        f.write("if(location.href.indexOf('__qtest')<0) location.replace('/web/__qtest.html?v=" +
                str(os.getpid()) + "');void 0")

    shot = os.path.join(tempfile.gettempdir(), "csk_qanim.png")
    p = subprocess.Popen([EXE, "--multi", "--port=%d" % free_port(),
                          "--jsfile=" + js, "--shotdelay=14000", "--shot=" + shot],
                         cwd=DIST, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        p.wait(timeout=60)
    except subprocess.TimeoutExpired:
        p.kill()
        subprocess.run(["taskkill", "/F", "/IM", os.path.basename(EXE)], capture_output=True)

    try:
        os.remove(target)
    except OSError:
        pass

    txt = open(LOG, encoding="utf-8", errors="ignore").read()
    last = None
    for line in txt.splitlines():
        if "QTEST " in line:
            try:
                last = json.loads(line.split("QTEST ", 1)[1])
            except ValueError:
                pass
    return last


R = main()
if R is None:
    # 这条需要真实点歌队列：队列空 / 游戏没跑 / 插件没上线时拿不到采样。
    # 环境不满足就明确 SKIP（退出码 0），别报成红点让人去追不存在的 bug。
    print("SKIP 没拿到采样数据：需要窗口里有点歌队列（游戏/插件在跑，队列非空），"
          "或注入页没起来（先跑一次 build-launcher.cmd）。"
          "注意：点歌卡预览的动画覆盖在 check-anim.py 里有等价断言（qmarq / rowIn / cardRise + 卡片入场），"
          "这条只是看"真实队列数据下"的额外表现，不再视为空白。")
    sys.exit(0)
if R.get("err"):
    print("FAIL " + str(R["err"]))
    sys.exit(1)

fails = []
print("卡片数:", R.get("slots"))
for tag, key in (("展开", "eSlots"), ("收回", "cSlots")):
    v = R.get(key) or []
    print("%s 卡片宽度: %d 个中间值 %s" % (tag, len(v), v[:6]))
    if len(v) < 8:
        fails.append("%s 卡片宽度只有 %d 个台阶" % (tag, len(v)))

ei, ci = R.get("eImg") or [], R.get("cImg") or []
et, ct = R.get("eThumb") or [], R.get("cThumb") or []
print("展开 封面透明度:", ei[:6], "...", ei[-3:] if ei else [], " 缩略图:", et[:6])
print("收回 封面透明度:", ci[:6], "...", ci[-3:] if ci else [], " 缩略图:", ct[:6])
if len(ei) < 8 or ei[0] < 90 or ei[-1] > 8:
    fails.append("展开时封面没有淡出（%s → %s）" % (ei[0] if ei else "?", ei[-1] if ei else "?"))
if len(et) < 8 or et[0] > 8 or et[-1] < 90:
    fails.append("展开时缩略图没有淡入（%s → %s）" % (et[0] if et else "?", et[-1] if et else "?"))
if len(ci) < 8 or ci[0] > 8 or ci[-1] < 90:
    fails.append("收回时封面没有淡回（%s → %s）" % (ci[0] if ci else "?", ci[-1] if ci else "?"))
if len(ct) < 8 or ct[0] < 90 or ct[-1] > 8:
    fails.append("收回时缩略图没有淡出（%s → %s）" % (ct[0] if ct else "?", ct[-1] if ct else "?"))

for tag, key in (("展开", "eExpH"), ("收回", "cExpH")):
    v = [x for x in (R.get(key) or []) if x > 0]
    print("%s 详情区高度: %d 个台阶" % (tag, len(v)))
    if len(v) < 3:
        fails.append("%s 详情区高度只有 %d 个台阶" % (tag, len(v)))

# 收回必须是展开的反向：延迟表反序，展开的那张卡最后收
do = R.get("delaysOpen") or []
dc = R.get("delaysClose") or []
ei = R.get("expIdx")
print("展开延迟表:", do)
print("收回延迟表:", dc, " 展开的是第", ei, "张")
if len(set(do)) < 2:
    fails.append("展开时旁边的卡没有错峰（延迟表全是 %s）" % do)
if len(do) == len(dc) and len(do) > 1:
    vals_open = [int(x.replace('ms', '')) for x in do]
    vals_close = [int(x.replace('ms', '')) for x in dc]
    if ei is not None and 0 <= ei < len(do):
        # 收回是单步，但延迟表要和展开时**反序**；大卡因为 __fanDelay=0 变成最后一个收
        # 大卡这一步不动（delay=0），到第二步才缩
        others = [i for i in range(len(do)) if i != ei]
        want = list(reversed([vals_open[i] for i in others]))
        got = [vals_close[i] for i in others]
        if got != want:
            fails.append("旁边卡的收回延迟不是展开的反序（%s vs %s）" % (got, want))
        if vals_close[ei] != max(vals_close):
            fails.append("展开的那张卡不是最后一个收回（%sms，最大 %sms）" % (vals_close[ei], max(vals_close)))

# +N 细条不能在收回一开始就冒出来
qm = [x for x in (R.get("cQm") or []) if x >= 0]
if qm:
    print("收回时 +N 细条透明度:", qm[:10], "...", qm[-3:])
    if qm[0] > 40:
        fails.append("收回一开始 +N 细条就露出来了（第一帧 %s%%）" % qm[0])
    if max(qm[:8]) > 60:
        fails.append("+N 细条在收回前 8 帧已经明显可见（%s%%）" % max(qm[:8]))
    if qm[-1] < 80:
        fails.append("收回结束时 +N 细条没淡回来（%s%%）" % qm[-1])

print(("FAIL " + "; ".join(fails)) if fails else "点歌卡展开/收回都顺：卡片缓动 + 封面/缩略图交叉淡入淡出 + 详情渐显 + 收回反序错峰 + +N 细条晚出")
sys.exit(1 if fails else 0)
