// 运行：npm install --no-save --package-lock=false puppeteer
//       node tests/overlay_combo_test.cjs
// 直接回放叠层的 SSE 输入；所有请求都在本地拦截，无需游戏、启动器或账号。
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const puppeteer = require('puppeteer');

async function test() {
  const browser = await puppeteer.launch({headless: true});
  try {
    const page = await browser.newPage();
    const html = fs.readFileSync(path.join(__dirname, '../web/index.html'));
    const runtime = fs.readFileSync(path.join(__dirname, '../web/runtime_state.js'));
    await page.setRequestInterception(true);
    page.on('request', req => {
      if (req.isNavigationRequest()) {
        return req.respond({contentType: 'text/html; charset=utf-8', body: html});
      }
      if (req.url().endsWith('/runtime_state.js')) {
        return req.respond({contentType: 'application/javascript', body: runtime});
      }
      // 空字形表让页面显示文本数字，便于直接断言 COMBO 和分母。
      const body = req.url().endsWith('/num_black.json') ? '{"chars":{}}' : '{}';
      return req.respond({contentType: 'application/json', body});
    });
    await page.evaluateOnNewDocument(() => {
      window.EventSource = class { constructor() { window.stream = this; } };
    });
    const digits = page.waitForResponse(r => r.url().endsWith('/num_black.json'));
    await page.goto('http://127.0.0.1/web/index.html');
    await (await digits).text();
    await page.waitForFunction(() => window.stream && window.stream.onmessage);

    async function check(label, game, expected, index = 11) {
      const actual = await page.evaluate(({game, index}) => {
        const state = {
          game: {music_id: 1, difficulty: 3, in_game: index === 11, ...game},
          flow: {ok: index >= 0, index}, request: {enabled: false}
        };
        window.stream.onmessage({data: JSON.stringify(state)});
        const current = document.querySelector('#combo').textContent;
        const peak = document.querySelector('#maxcombo');
        return current + (peak.classList.contains('off') ? '' : peak.textContent);
      }, {game, index});
      assert.equal(actual, expected, label);
    }

    const snapshot = {justice_crit: 1852, justice: 38, attack: 6, miss: 4, combo: 200, max_combo: 1335};
    await check('中途打开叠层', snapshot, '200/1335');
    await check('重复快照', snapshot, '200/1335');
    await check('同帧命中与 MISS，当前连击为零', {...snapshot, justice_crit: 1856, miss: 5, combo: 0}, '0/1335');
    await check('旧插件：夹杂过渡值', {...snapshot, score_disp_combo: 9999}, '200/1335');
    await check('旧插件：有可靠的 HUD 当前连击', {...snapshot, score_disp_combo: 201}, '201/1335');
    await check('旧插件：断连后 HUD 归零', {...snapshot, miss: 5, combo: 1, score_disp_combo: 0}, '0/1335');
    await check('单曲结算', snapshot, '200/1335', 12);
    await check('结算时计数已清空', {}, '200/1335', 13);
    await check('同一首重开，首批双押', {justice_crit: 2, combo: 0}, '2');
    await check('无 MISS 时包含 ATTACK', {justice_crit: 8, justice: 1, attack: 1}, '10');
    await check('换难度', {difficulty: 2, justice_crit: 1}, '1');
    await check('回选曲', {}, '0', 6);
    await check('相同最大值应重新渲染', {...snapshot, difficulty: 2}, '200/1335');
    await check('换曲', {music_id: 2, justice_crit: 5}, '5');
    await check('流程丢失，局内继续显示', {...snapshot, in_game: true}, '200/1335', -1);
    await check('流程丢失，退出对局', {in_game: false}, '0', -1);
    await check('同曲新一局 AJ', {in_game: true, justice_crit: 2372, justice: 8,
      combo: 2378, max_combo: 2378}, '2380', -1);
    await check('回选曲，清空旧插件状态', {}, '0', 6);

    const live = {in_game: true, chart_active: true, raw_combo_valid: true,
      justice_crit: 100, combo: 98, max_combo: 98, note_total: 102};
    await check('原生优先，不用判定数补差', live, '98');
    await check('丢失 flow，原生 0 有效', {...live, miss: 1, combo: 0}, '0/98', -1);
    await check('拒绝超出判定数的原生读数', {...live, miss: 1, combo: 9999, max_combo: 9999}, '0/98', -1);
    const end = {...live, justice_crit: 101, miss: 1, combo: 1, result_score: 990000};
    await check('最后一拍', end, '1/98', -1);
    await check('估算结算，冻结原生读数', {...end, chart_active: false, combo: 0}, '1/98', -1);
    await check('恢复 flow，结算计数清空', {raw_combo_valid: false}, '1/98', 12);
    await check('同曲新局，即使旧结算分仍在', {...live, result_score: 990000,
      justice_crit: 1, combo: 1, max_combo: 1}, '1', -1);
    await check('未验证的原生值不走旧版估算', {...live, music_id: 2, raw_combo_valid: false}, '0');
    await check('原生值恢复', {...live, music_id: 2}, '98');
    await check('同曲直接重开，计数回落', {...live, music_id: 2, justice_crit: 2,
      combo: 2, max_combo: 2}, '2');
    await check('奖励画面不保留成绩卡', live, '0', 14);
    const unknown = {...live, music_id: 3, note_total: 0};
    await check('物量未知，第一帧', unknown, '98');
    await check('物量未知，不能把已有判定数当作终局', {...unknown, miss: 1, combo: 0}, '0/98');
    console.log('overlay_combo_test passed');
  } finally {
    await browser.close();
  }
}

test().catch(err => { console.error(err); process.exitCode = 1; });
