# -*- coding: utf-8 -*-
"""预览/卡片动画还原检查。

两件事必须成立：
  1) 启动器里的预览（计分板 / 点歌卡 / 弹幕栏）用的是叠层自己的页面且没带 lite=1
     —— lite 会 animation:none，卡片入场(cardRise)、跑马灯(qmarq)、呼吸(curBreath) 全停
  2) 启动器补丁 app.css 只加不抢：把它整个禁用后重新量一遍，
     设计稿里本来有 transition/animation 的元素，在补丁生效时不能被吃掉
"""
import json, subprocess, sys, socket, os, tempfile, uuid

ROOT = r"X:\AI\DSH\chunithm tools\chunithm-streamkit"
EXE = os.path.join(ROOT, "launcher", "dist", "ChunithmBililiveKit.Launcher.exe")
LOG = os.path.expandvars(r"%LOCALAPPDATA%\ChunithmBililiveKit\launcher.log")
TOKEN = "ANIMP" + uuid.uuid4().hex[:8]


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


JS = r"""(function(){
var TOKEN='__TOKEN__';
function post(o){
  try{window.chrome.webview.postMessage(JSON.stringify({cmd:'log',msg:TOKEN+' '+JSON.stringify(o)}));}catch(e){}
}
function sleep(ms){return new Promise(function(r){setTimeout(r,ms)});}
var SEL='.rail-item,#pages .card,#pages .bcard,#pages .btn,#pages .sw,#pages .tab,.pvbar button,.qprev,.pvonly';
function snap(){
  var els=document.querySelectorAll(SEL),out=[];
  for(var i=0;i<els.length;i++){
    var c=getComputedStyle(els[i]);
    out.push({t:els[i].tagName.toLowerCase(),c:(els[i].getAttribute('class')||'').slice(0,32),
              td:c.transitionDuration,an:c.animationName});
  }
  return out;
}
function countAnim(doc,sel){
  var els=doc.querySelectorAll(sel),tot=0,hit=0,first='';
  for(var i=0;i<els.length;i++){
    tot++;
    var an=doc.defaultView.getComputedStyle(els[i]).animationName||'none';
    if(an!=='none'){hit++;if(!first)first=an;}
  }
  return {tot:tot,hit:hit,first:first};
}
function frameReady(sel){
  var box=document.querySelector(sel);
  var fr=box&&box.querySelector('iframe');
  if(!fr) return false;
  var d=null; try{d=fr.contentDocument;}catch(e){return false;}
  return !!(d&&d.readyState==='complete'&&d.querySelectorAll('*').length>30);
}
async function waitFrame(sel){
  for(var i=0;i<8;i++){ if(frameReady(sel)) return true; await sleep(150); }
  return false;
}
function probe(sel){
  var out={sel:sel,ok:false};
  var box=document.querySelector(sel);
  if(!box){out.why='no box';return out;}
  var fr=box.querySelector('iframe');
  if(!fr){out.why='no iframe';return out;}
  out.src=fr.getAttribute('src')||'';
  var d=null;
  try{d=fr.contentDocument;}catch(e){}
  if(!d||!d.documentElement){out.why='cross-origin';return out;}
  out.lite=d.documentElement.classList.contains('lite');
  out.n=d.querySelectorAll('*').length;
  var all=d.querySelectorAll('*'),anim=0,names={},samples=[];
  for(var i=0;i<all.length;i++){
    var an=d.defaultView.getComputedStyle(all[i]).animationName||'none';
    if(an!=='none'){
      anim++;
      names[an]=1;
      if(samples.length<4){
        samples.push(an+'@'+(all[i].id?('#'+all[i].id):('.'+String(all[i].getAttribute('class')||'?').split(' ')[0])));
      }
    }
  }
  out.anim=anim;out.samples=samples;out.names=Object.keys(names);
  out.qslot=countAnim(d,'.qslot');
  out.card=countAnim(d,'.card');
  out.ok=true;
  return out;
}
function click(p){
  var els=[].slice.call(document.querySelectorAll('.rail-item'));
  for(var i=0;i<els.length;i++) if(els[i].dataset.p===p){els[i].click();return true;}
  return false;
}
(async function(){
 try{
  var R={href:location.href,ready:document.readyState,rail:document.querySelectorAll('.rail-item').length};
  if(!R.rail){ post({err:'侧栏没有加载（页面没起来）',href:R.href}); return; }

  post('S1 rail='+R.rail);
  click('3'); await sleep(2200);
  post('S2 slept3');
  var app=snap();
  post('S3 snap='+app.length);
  var link=document.querySelector('link[href*="ui-shell/app.css"]');
  var des=null;
  if(link){ link.disabled=true; await sleep(320); des=snap(); link.disabled=false; await sleep(320); }
  var lost=[];
  if(des&&des.length===app.length){
    for(var i=0;i<des.length;i++){
      var a=app[i],d2=des[i];
      if(d2.td&&d2.td!=='0s'&&(!a.td||a.td==='0s')) lost.push(d2.t+'.'+d2.c+' 过渡 '+d2.td+'→'+(a.td||'?'));
      if(d2.an&&d2.an!=='none'&&(!a.an||a.an==='none')) lost.push(d2.t+'.'+d2.c+' 动画 '+d2.an+'→'+(a.an||'?'));
    }
  }
  R.shell={n:app.length,hasLink:!!link,appTrans:app.filter(function(x){return x.td&&x.td!=='0s'}).length,
           designTrans:(des||[]).filter(function(x){return x.td&&x.td!=='0s'}).length,
           sameLen:(des||[]).length===app.length,lost:lost.slice(0,8)};
  post('S4 shell done lost='+lost.length);
  await waitFrame('#pvw');
  R.board=probe('#pvw');
  post('S5 board ok='+(R.board&&R.board.ok)+' anim='+(R.board&&R.board.anim));

  click('4'); await sleep(2400);
  post('S6 slept4');
  await waitFrame('#pg-live .qprev');
  await waitFrame('#pvwChat');
  R.queue=probe('#pg-live .qprev');
  R.chat=probe('#pvwChat');
  post(R);
 }catch(e){ post({err:String(e),stack:String((e&&e.stack)||'').slice(0,300)}); }
})();
})();void 0
"""


def run():
    js = os.path.join(tempfile.gettempdir(), "csk_anim.js")
    with open(js, "w", encoding="utf-8") as f:
        f.write(JS.replace("__TOKEN__", TOKEN))
    shot = os.path.join(tempfile.gettempdir(), "csk_anim.png")
    p = subprocess.Popen([EXE, "--multi", "--port=%d" % free_port(),
                          "--jsfile=" + js, "--shotdelay=12000", "--shot=" + shot],
                         cwd=os.path.dirname(EXE), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        p.wait(timeout=70)
    except subprocess.TimeoutExpired:
        p.kill()
        subprocess.run(["taskkill", "/F", "/IM", os.path.basename(EXE)], capture_output=True)


def load():
    txt = open(LOG, encoding="utf-8", errors="ignore").read()
    lines = [l for l in txt.splitlines() if TOKEN + " " in l]
    if not lines:
        print("FAIL 没拿到动画审计结果（注入脚本没跑起来）")
        sys.exit(1)
    for line in reversed(lines):
        try:
            val = json.loads(line.split(TOKEN + " ", 1)[1])
        except ValueError:
            continue
        if isinstance(val, dict):
            return val
    print("FAIL 注入脚本只回了调试标记，没回结果: " + lines[-1].split(TOKEN + " ", 1)[1][:120])
    sys.exit(1)


run()
R = load()
if R.get("err"):
    print("FAIL 注入脚本报错: %s" % R["err"])
    sys.exit(1)

fails, notes = [], []
if not R.get("rail"):
    fails.append("侧栏没加载")
notes.append("页面 %s ready=%s" % (R.get("href"), R.get("ready")))


def frame(name, key, need_slot=False):
    f = R.get(key) or {}
    if not f.get("ok"):
        fails.append("%s 读不到内部文档(%s)" % (name, f.get("why") or "无数据"))
        return
    if f.get("lite"):
        fails.append("%s 带了 lite=1：animation:none，卡片动画全停" % name)
    if not f.get("anim"):
        fails.append("%s 内部一个动画元素都没有" % name)
    if need_slot:
        q = f.get("qslot") or {}
        if not q.get("hit"):
            fails.append("%s 点歌卡没有入场动画(命中 %s/%s)" % (name, q.get("hit"), q.get("tot")))
    q = f.get("qslot") or {}
    c = f.get("card") or {}
    notes.append("%s src=%s lite=%s 元素=%s 动画元素=%s 动画名=%s 卡片入场=%s" % (
        name, f.get("src"), f.get("lite"), f.get("n"), f.get("anim"),
        ",".join(f.get("names") or []), "cardRise" in (f.get("names") or [])))


frame("计分板预览", "board")
frame("点歌卡预览", "queue", need_slot=True)
frame("弹幕栏预览", "chat")

sh = R.get("shell") or {}
if not sh.get("hasLink"):
    fails.append("没找到 app.css（补丁没注入）")
if not sh.get("sameLen"):
    fails.append("补丁前后取样数量不一致，没法对比")
for x in sh.get("lost") or []:
    fails.append("补丁吃掉设计稿动效: " + x)
notes.append("外壳: 补丁后带过渡 %s / 设计稿 %s（取样 %s）" % (
    sh.get("appTrans"), sh.get("designTrans"), sh.get("n")))

for n in notes:
    print("  " + n)
print(("FAIL " + "; ".join(fails)) if fails else "卡片动画完整：预览无 lite、入场动画在跑、外壳过渡未被补丁吃掉")
sys.exit(1 if fails else 0)
