  // ================= 自定义布局编辑器 =================
  var FL_BLOCKS = [
    ['jacket', '封面'], ['title', '标题'], ['artist', '艺术家'],
    ['badges', '徽章'], ['diffrow', '难度栏'], ['score', '分数'],
    ['comboWrap', '连击'], ['judges', '判定'], ['feed', '判定流']
  ];
  var FL_SNAP = 6, FL_MIN = 16;
  var layout_now = { w: 480, h: 560, blocks: {} };
  var flHist = [], flSel = null;

  function flDeep(o) { return JSON.parse(JSON.stringify(o)); }

  function flApplyRow(el, b) {
    el.classList.add('fl');
    el.style.left = b.x + 'px';
    el.style.top = b.y + 'px';
    el.style.width = b.w > 0 ? b.w + 'px' : '';
    el.style.height = b.h > 0 ? b.h + 'px' : '';
    el.style.fontSize = b.fs > 0 ? b.fs + 'px' : '';
    el.style.zoom = b.z > 0 && b.z !== 100 ? (b.z / 100) : '';
    el.style.display = b.hide ? 'none' : '';
  }

  function flApply(lay) {
    if (!lay || !lay.blocks) return false;
    panel.classList.add('freelayout');
    panel.style.width = (lay.w || 480) + 'px';
    panel.style.height = (lay.h || 560) + 'px';
    for (var i = 0; i < FL_BLOCKS.length; ++i) {
      var k = FL_BLOCKS[i][0], b = lay.blocks[k], el = $(k);
      if (b && el) flApplyRow(el, b);
    }
    if (document.body.classList.contains('editing')) flHandles();
    return true;
  }

  function flPushUndo() {
    flHist.push(flDeep(layout_now));
    if (flHist.length > 60) flHist.shift();
  }
  function flUndo() {
    if (!flHist.length) return;
    layout_now = flHist.pop();
    flApply(layout_now);
    flSyncInputs();
  }

  // 计算吸附线：画布边缘/中线 + 其它组件边缘/中线
  function flLines(exceptKey) {
    var xs = [0, layout_now.w / 2, layout_now.w];
    var ys = [0, layout_now.h / 2, layout_now.h];
    for (var i = 0; i < FL_BLOCKS.length; ++i) {
      var k = FL_BLOCKS[i][0];
      if (k === exceptKey) continue;
      var b = layout_now.blocks[k];
      if (!b || b.hide) continue;
      var w = b.w || 0, h = b.h || 0;
      xs.push(b.x, b.x + w / 2, b.x + w);
      ys.push(b.y, b.y + h / 2, b.y + h);
    }
    return { xs: xs, ys: ys };
  }

  // 在候选线里找最近的可吸附目标（返回吸附后的起点与线位置）
  function flSnap(start, size, lines) {
    var edges = [start, start + size / 2, start + size];
    var bestD = FL_SNAP + 1, bestPos = start, bestLine = null;
    for (var e = 0; e < 3; ++e) {
      for (var i = 0; i < lines.length; ++i) {
        var d = Math.abs(lines[i] - edges[e]);
        if (d < bestD) {
          bestD = d;
          bestPos = start + (lines[i] - edges[e]);
          bestLine = lines[i];
        }
      }
    }
    if (bestLine === null) return { pos: start, line: null };
    return { pos: bestPos, line: bestLine };
  }

  var flGuides = [];
  function flShowGuides(gx, gy) {
    for (var i = 0; i < flGuides.length; ++i) flGuides[i].remove();
    flGuides = [];
    if (gx !== null) {
      var v = document.createElement('div');
      v.className = 'flguide v';
      v.style.left = gx + 'px';
      panel.appendChild(v);
      flGuides.push(v);
    }
    if (gy !== null) {
      var h = document.createElement('div');
      h.className = 'flguide h';
      h.style.top = gy + 'px';
      panel.appendChild(h);
      flGuides.push(h);
    }
  }

  function flSelect(k) {
    for (var i = 0; i < FL_BLOCKS.length; ++i) {
      var el = $(FL_BLOCKS[i][0]);
      if (el) el.classList.toggle('sel', FL_BLOCKS[i][0] === k);
    }
    flSel = k;
    flInfo(k);
  }

  function flInfo(k) {
    var el = $('flinfo');
    var b = k ? layout_now.blocks[k] : null;
    if (!el) return;
    if (!b) { el.textContent = '拖动组件调整位置（Shift 拖动 = 忽略吸附）'; return; }
    el.textContent = k + '  x=' + b.x + '  y=' + b.y + '  w=' + b.w + '  h=' + b.h + '  缩放=' + (b.z || 100) + '%';
  }

  // 缩放柄：独立图层，覆盖在每个组件右下角（<img> 不能塞子元素）
  function flHandles() {
    var layer = $('flhandles');
    if (!layer) {
      layer = document.createElement('div');
      layer.id = 'flhandles';
      panel.appendChild(layer);
    }
    layer.innerHTML = '';
    for (var i = 0; i < FL_BLOCKS.length; ++i) {
      var k = FL_BLOCKS[i][0], b = layout_now.blocks[k], el = $(k);
      if (!b || b.hide || !el) continue;
      var w = b.w || el.offsetWidth, h = b.h || el.offsetHeight;
      var hd = document.createElement('div');
      hd.className = 'flhandle';
      hd.setAttribute('data-k', k);
      hd.style.left = (b.x + w - 6) + 'px';
      hd.style.top = (b.y + h - 6) + 'px';
      layer.appendChild(hd);
      hd.addEventListener('mousedown', flResizeMaker(k));
    }
  }

  function flResizeMaker(k) {
    return function (ev) {
      if (ev.button !== 0) return;
      ev.preventDefault();
      ev.stopPropagation();
      flSelect(k);
      flPushUndo();
      var b = layout_now.blocks[k], el = $(k);
      var sx = ev.clientX, sy = ev.clientY;
      var ow = b.w || el.offsetWidth, oh = b.h || el.offsetHeight;
      function mv(e) {
        b.w = Math.max(FL_MIN, Math.round(ow + (e.clientX - sx)));
        b.h = Math.max(FL_MIN, Math.round(oh + (e.clientY - sy)));
        el.style.width = b.w + 'px';
        el.style.height = b.h + 'px';
        flHandles();
        flInfo(k);
      }
      function up() {
        document.removeEventListener('mousemove', mv);
        document.removeEventListener('mouseup', up);
      }
      document.addEventListener('mousemove', mv);
      document.addEventListener('mouseup', up);
    };
  }

  function flBind(k) {
    var el = $(k);
    if (!el) return;

    el.addEventListener('mousedown', function (ev) {
      if (ev.button !== 0) return;
      if (ev.target.classList.contains('flhandle')) return;
      ev.preventDefault();
      ev.stopPropagation();
      flSelect(k);
      flPushUndo();

      var b = layout_now.blocks[k];
      var sx = ev.clientX, sy = ev.clientY, ox = b.x, oy = b.y;
      var bw = b.w || el.offsetWidth, bh = b.h || el.offsetHeight;
      var lines = flLines(k);

      function mv(e) {
        var nx = ox + (e.clientX - sx), ny = oy + (e.clientY - sy);
        var gx = null, gy = null;
        if (!e.shiftKey) {
          var rxs = flSnap(nx, bw, lines.xs);
          var rys = flSnap(ny, bh, lines.ys);
          if (rxs.line !== null) { nx = rxs.pos; gx = rxs.line; }
          if (rys.line !== null) { ny = rys.pos; gy = rys.line; }
        }
        b.x = Math.round(nx);
        b.y = Math.round(ny);
        el.style.left = b.x + 'px';
        el.style.top = b.y + 'px';
        flShowGuides(gx, gy);
        flHandles();
        flInfo(k);
      }
      function up() {
        document.removeEventListener('mousemove', mv);
        document.removeEventListener('mouseup', up);
        flShowGuides(null, null);
      }
      document.addEventListener('mousemove', mv);
      document.addEventListener('mouseup', up);
    });
  }

  function flSyncInputs() {
    var ins = document.querySelectorAll('#flside input[data-k]');
    for (var i = 0; i < ins.length; ++i) {
      var t = ins[i], k = t.getAttribute('data-k'), p = t.getAttribute('data-p');
      var b = layout_now.blocks[k];
      if (!b) continue;
      if (p === 'hide') t.checked = !!b.hide;
      else if (p === 'z') t.value = b.z || 100;
      else t.value = b[p] || 0;
    }
  }

  function flSidebar() {
    var side = document.createElement('div');
    side.id = 'flside';
    side.innerHTML =
      '<b>布局编辑</b>' +
      '<div id="flinfo"></div>' +
      '<div class="flcanvas">画布 ' +
      '<input type="number" id="flw" step="20"> × <input type="number" id="flh" step="20"></div>' +
      '<div id="fllist"></div>' +
      '<button id="flsave">写入插件</button>' +
      '<button id="flesave">保存本地</button>' +
      '<button id="flreset">重置</button>' +
      '<button id="flundo">撤销</button>' +
      '<div id="flmsg"></div>' +
      '<div class="fltip">Shift+拖动 = 忽略吸附 · Ctrl+Z = 撤销</div>';
    document.body.appendChild(side);

    $('flw').value = layout_now.w;
    $('flh').value = layout_now.h;
    $('flw').addEventListener('change', function () {
      flPushUndo();
      layout_now.w = parseInt(this.value, 10) || 480;
      flApply(layout_now);
    });
    $('flh').addEventListener('change', function () {
      flPushUndo();
      layout_now.h = parseInt(this.value, 10) || 560;
      flApply(layout_now);
    });

    var list = $('fllist');
    for (var i = 0; i < FL_BLOCKS.length; ++i) {
      (function (k, label) {
        var row = document.createElement('div');
        row.className = 'flrow';
        row.innerHTML = '<span>' + label + '</span>' +
          '<label>W<input type="number" data-k="' + k + '" data-p="w" step="4"></label>' +
          '<label>H<input type="number" data-k="' + k + '" data-p="h" step="4"></label>' +
          '<label>缩放%<input type="number" data-k="' + k + '" data-p="z" step="5" min="10" max="400"></label>' +
          '<label><input type="checkbox" data-k="' + k + '" data-p="hide">隐藏</label>';
        list.appendChild(row);
        row.addEventListener('input', function (ev) {
          var t = ev.target, kk = t.getAttribute('data-k'), pp = t.getAttribute('data-p');
          if (!kk || !pp) return;
          var b = layout_now.blocks[kk];
          if (!b) return;
          flPushUndo();
          if (pp === 'hide') b.hide = t.checked;
          else b[pp] = parseInt(t.value, 10) || 0;
          flApply(layout_now);
        });
      })(FL_BLOCKS[i][0], FL_BLOCKS[i][1]);
    }
    flSyncInputs();

    $('flsave').addEventListener('click', function () {
      var msg = $('flmsg');
      msg.textContent = '保存中…';
      fetch(API + '/layout', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(layout_now)
      }).then(function (r) { return r.json(); })
        .then(function (j) { msg.textContent = j.ok ? '已写入 layout.json' : '写入失败（需游戏运行）'; })
        .catch(function () { msg.textContent = '写入失败（需游戏运行，可用「导出文件」）'; });
    });

    // 导出：不依赖游戏，直接存到磁盘
    $('flesave').addEventListener('click', function () {
      var msg = $('flmsg');
      var text = JSON.stringify(layout_now, null, 2);
      if (window.showSaveFilePicker) {
        window.showSaveFilePicker({
          suggestedName: 'layout.json',
          types: [{ description: 'JSON', accept: { 'application/json': ['.json'] } }]
        }).then(function (h) { return h.createWritable(); })
          .then(function (w) { return w.write(text).then(function () { return w.close(); }); })
          .then(function () { msg.textContent = '已保存 layout.json'; })
          .catch(function (e) {
            if (!e || e.name !== 'AbortError')
              msg.textContent = '保存失败：' + (e && e.message ? e.message : e);
          });
      } else {
        var blob = new Blob([text], { type: 'application/json' });
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'layout.json';
        a.click();
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
        msg.textContent = '已下载 layout.json，请放入 bin\\chunithm_streamkit\\';
      }
    });

    $('flreset').addEventListener('click', function () { location.reload(); });
    $('flundo').addEventListener('click', flUndo);
    document.addEventListener('keydown', function (ev) {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z') {
        ev.preventDefault();
        flUndo();
      }
    });
  }

  function flStart() {
    document.body.classList.add('editing');
    panel.classList.remove('hidden');

    var pr0 = panel.getBoundingClientRect();
    layout_now = { w: Math.max(420, Math.round(pr0.width)), h: Math.max(480, Math.round(pr0.height)), blocks: {} };
    for (var i = 0; i < FL_BLOCKS.length; ++i) {
      var k = FL_BLOCKS[i][0], el = $(k);
      if (!el) continue;
      var r = el.getBoundingClientRect();
      layout_now.blocks[k] = {
        x: Math.round(r.left - pr0.left),
        y: Math.round(r.top - pr0.top),
        w: Math.round(r.width),
        h: Math.round(r.height),
        fs: 0,
        z: 100,
        hide: false
      };
    }
    flApply(layout_now);
    for (var j = 0; j < FL_BLOCKS.length; ++j) flBind(FL_BLOCKS[j][0]);
    flSidebar();
    flInfo(null);
  }

  var isEdit = location.search.indexOf('edit=1') >= 0;
  if (isEdit) {
    flStart();
  } else {
    fetch(API + '/layout', { cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (lay) { if (lay && lay.blocks) { layout_now = lay; flApply(lay); } })
      .catch(function () {});
  }
})();
