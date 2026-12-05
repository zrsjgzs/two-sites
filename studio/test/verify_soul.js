/* 回归：灵魂库编辑栏（viewSoul 可编辑 + editSoul 保存）
   运行：node test/verify_soul.js [app.js 路径] */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const appPath = process.argv[2] || path.join(__dirname, '..', 'app.js');
const src = fs.readFileSync(appPath, 'utf8');

let pass = 0, fail = 0;
function ok(cond, name, extra) {
  if (cond) { pass++; console.log('  ✓ ' + name); }
  else { fail++; console.log('  ✗ ' + name + (extra ? '  ' + extra : '')); }
}

/* ---- mock 环境 ---- */
const builtIns = {
  String, Number, Array, Object, Map, Set, Symbol, Function,
  Date, Math, JSON, RegExp, Error, TypeError, RangeError,
  isNaN, isFinite, parseInt, parseFloat, clearTimeout, clearInterval,
  Promise, Proxy, Reflect,
};
const sandbox = {
  console,
  ...builtIns,
  localStorage: { _data: {}, getItem(k) { return this._data[k] !== undefined ? this._data[k] : null; }, setItem(k, v) { this._data[k] = String(v); }, removeItem(k) { delete this._data[k]; } },
  S: { souls: [{ id: 's1', name: '国风权谋', avatar: '谋', src: '自建', desc: '写权谋', cat: '栏目', tags: ['男频', '权谋'], prompt: '原 prompt' }], soulCat: '全部' },
  DB: { k: n => 'wb_' + n, set(n, v) { sandbox.localStorage.setItem('wb_' + n, JSON.stringify(v)); return true; }, get(n, d) { try { const r = sandbox.localStorage.getItem('wb_' + n); return r !== null ? JSON.parse(r) : d; } catch (_) { return d; } } },
  toast: () => {},
  confirm: () => true,
  closeModal: () => {},
  uid: () => 'new-' + Math.random().toString(36).slice(2, 6),
  $: sel => { if (!sandbox._els[sel]) sandbox._els[sel] = { id: sel, innerHTML: '', textContent: '', value: '' }; return sandbox._els[sel]; },
  _els: {},
};
sandbox.esc = s => String(s || '').replace(/[&<"]/g, c => ({ '&': '&amp;', '<': '&lt;', '"': '&quot;' }[c]));
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

/* 提取 viewSoul / editSoul / modal / renderSouls / copy */
function extract(name) {
  const re = new RegExp('function\\s+' + name + '\\s*\\([^)]*\\)\\s*\\{[\\s\\S]*?\\n\\}');
  const m = src.match(re);
  return m ? m[0] : null;
}
/* viewSoul / editSoul 函数体含嵌套箭头，用宽松边界（到下一个 \nfunction 或行尾空行 + /*） */
function extractSoulFn(name) {
  const startIdx = src.indexOf('function ' + name + '(');
  if (startIdx === -1) return null;
  // 从 function name( 开始，数大括号配对
  let i = src.indexOf('{', startIdx);
  let depth = 0, j = i;
  for (; j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}') { depth--; if (depth === 0) break; }
  }
  return src.slice(startIdx, j + 1);
}

const viewSoulFn = extractSoulFn('viewSoul');
const editSoulFn = extractSoulFn('editSoul');
const renderSoulsFn = extract('renderSouls');
ok(!!viewSoulFn, '提取到 viewSoul');
ok(!!editSoulFn, '提取到 editSoul');
ok(!!renderSoulsFn, '提取到 renderSouls');

/* modal / copy / delSoul stub */
sandbox.modal = (title, body, foot) => { sandbox._modalTitle = title; sandbox._modalBody = body; sandbox._modalFoot = foot; };
sandbox.copy = () => {};
sandbox.delSoul = () => {};
sandbox.soulMaturity = s => ({ pct: 0, label: '未使用', u: 0 });

/* 注入 */
if (viewSoulFn) vm.runInContext('globalThis.viewSoul = ' + viewSoulFn.replace(/^function viewSoul/, 'function') + ';', sandbox);
if (editSoulFn) vm.runInContext('globalThis.editSoul = ' + editSoulFn.replace(/^function editSoul/, 'function') + ';', sandbox);
if (renderSoulsFn) vm.runInContext('globalThis.renderSouls = ' + renderSoulsFn.replace(/^function renderSouls/, 'function') + ';', sandbox);

console.log('\n[1] viewSoul 弹窗含编辑表单 + 保存按钮');
sandbox._modalBody = '';
sandbox.viewSoul('s1');
ok(sandbox._modalBody.includes('eSName'), '弹窗含名称输入框 eSName');
ok(sandbox._modalBody.includes('eSAv'), '弹窗含头像字输入框');
ok(sandbox._modalBody.includes('eSCat'), '弹窗含分类下拉');
ok(sandbox._modalBody.includes('eSTags'), '弹窗含标签输入框');
ok(sandbox._modalBody.includes('eSDesc'), '弹窗含描述输入框');
ok(sandbox._modalBody.includes('soulView'), '弹窗含 Prompt textarea（可编辑）');
ok(sandbox._modalFoot && sandbox._modalFoot.includes('editSoul'), '弹窗有保存按钮（调 editSoul）');

console.log('\n[2] editSoul 保存：改字段写回 S.souls + DB');
// editSoul 里 $('#eSName') 传的是 '#eSName'（带 #），$ 自动创建 sandbox._els['#eSName']
['#eSName', '#eSAv', '#eSCat', '#eSTags', '#eSDesc', '#soulView'].forEach(k => sandbox.$(k));
// 模拟用户改了字段
sandbox._els['#eSName'].value = '国风权谋v2';
sandbox._els['#eSAv'].value = '策';
sandbox._els['#eSCat'].value = '自定义';
sandbox._els['#eSTags'].value = '男频,权谋,长篇';
sandbox._els['#eSDesc'].value = '写权谋（改后）';
sandbox._els['#soulView'].value = '新 prompt 全文';
sandbox.editSoul('s1');
const s1 = sandbox.S.souls.find(x => x.id === 's1');
ok(s1.name === '国风权谋v2', '名称已更新');
ok(s1.avatar === '策', '头像字已更新');
ok(s1.cat === '自定义', '分类已更新');
ok(JSON.stringify(s1.tags) === JSON.stringify(['男频', '权谋', '长篇']), '标签已更新');
ok(s1.desc === '写权谋（改后）', '描述已更新');
ok(s1.prompt === '新 prompt 全文', 'Prompt 已更新');
const raw = sandbox.localStorage.getItem('wb_souls');
ok(raw && raw.includes('国风权谋v2'), 'DB 已落盘（localStorage 含新值）');

console.log('\n[3] editSoul 名称为空时拦截');
sandbox.S.souls[0].name = '临时';
sandbox._els['#eSName'].value = '   ';
let toastMsg = '';
const origToast = sandbox.toast;
sandbox.toast = m => { toastMsg = m; };
sandbox.editSoul('s1');
ok(toastMsg === '名称不能为空', '空名称被拦截并提示');
sandbox.toast = origToast;
ok(sandbox.S.souls[0].name === '临时', '未保存（仍为原值）');

console.log('\n[4] 静态：灵魂卡"查看"已改"编辑" + 编辑栏存在');
ok(src.includes('onclick="viewSoul(\'${s.id}\')">编辑</button>'), '灵魂卡按钮文案为「编辑」');
ok(editSoulFn.includes('DB.set'), 'editSoul 写回 DB');
ok(viewSoulFn.includes('编辑'), 'viewSoul 弹窗标题含「编辑」');

console.log('\n结果：' + pass + ' 通过 / ' + fail + ' 失败');
process.exit(fail ? 1 : 0);
