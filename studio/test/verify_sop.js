/* 回归：生成 SOP（八步）可编辑 + 重置 + 生成提示词按当前步骤组装
   运行：node test/verify_sop.js [app.js 路径] */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const appPath = process.argv[2] || path.join(__dirname, '..', 'app.js');
const src = fs.readFileSync(appPath, 'utf8');

let pass = 0, fail = 0;
function ok(cond, name) {
  if (cond) { pass++; console.log('  ✓ ' + name); }
  else { fail++; console.log('  ✗ ' + name); }
}

/* 提取函数源码 */
function extractFn(code, name) {
  const re = new RegExp('(?:async\\s+)?function\\s+' + name + '\\b[\\s\\S]*?\\n}');
  const m = code.match(re);
  return m ? m[0] : null;
}

const builtIns = {
  String, Number, Array, Object, Map, Set, Symbol, Function,
  Date, Math, JSON, RegExp, Error, TypeError, RangeError,
  isNaN, isFinite, parseInt, parseFloat, clearTimeout, clearInterval,
  Promise, Proxy, Reflect
};

const sandbox = {
  console,
  ...builtIns,
  $: sel => {
    if (!sandbox._els[sel]) sandbox._els[sel] = {
      id: sel, innerHTML: '', textContent: '', value: '', checked: false,
      dataset: {}, classList: { add() {}, remove() {}, toggle() {} },
      style: {}
    };
    return sandbox._els[sel];
  },
  $$: sel => {
    if (!sandbox._els[sel]) return [];
    const items = [];
    Object.values(sandbox._els).forEach(el => {
      const key = String(sel).replace(/^#/, '');
      if (el.id === key) items.push(el);
    });
    return items;
  },
  localStorage: {
    _data: {},
    getItem(k) { return this._data[k] !== undefined ? this._data[k] : null; },
    setItem(k, v) { this._data[k] = String(v); },
    removeItem(k) { delete this._data[k]; },
  },
  toast: () => {},
  confirm: () => true,
  _els: {},
};
sandbox.esc = s => String(s || '').replace(/[&<"]/g, c => ({ '&': '&amp;', '<': '&lt;', '"': '&quot;' }[c]));
sandbox.window = sandbox;
sandbox.globalThis = sandbox;

vm.createContext(sandbox);

/* 注入 SOP_STEPS（与真实 app.js 保持同步的最小版本） */
const SOP_STEPS = [
  { t: '注入文风', d: '主灵魂 + 消痕灵魂', warn: false },
  { t: '注入不变层', d: '项目宪法', warn: false },
  { t: '注入变层', d: '人物状态卡', warn: false },
  { t: '注入近期剧情', d: '摘要链 N-3~N-1', warn: false },
  { t: '注入待办', d: '伏笔清单', warn: false },
  { t: '注入本章任务', d: '章节细纲', warn: false },
  { t: '生成正文', d: '按注入顺序', warn: false },
  { t: '回写状态', d: '摘要/状态/伏笔', warn: true },
];
sandbox.SOP_STEPS = SOP_STEPS;
sandbox.DB = {
  k: n => 'wb_' + n,
  get(n, d) { try { const raw = sandbox.localStorage.getItem(sandbox.DB.k(n)); return raw !== null ? JSON.parse(raw) : d; } catch (_) { return d; } },
  set(n, v) {
    if (v === null) { sandbox.localStorage.removeItem(sandbox.DB.k(n)); return; }
    try { sandbox.localStorage.setItem(sandbox.DB.k(n), JSON.stringify(v)); } catch (_) {}
  }
};

/* 注入被测函数 */
['getSopSteps', 'saveSopSteps', 'renderSopList', 'resetSopSteps'].forEach(n => {
  const fnSrc = extractFn(src, n);
  ok(!!fnSrc, '提取到 ' + n);
  if (fnSrc) vm.runInContext(fnSrc, sandbox);
});

console.log('\n[1] 默认返回八步');
const def = sandbox.getSopSteps();
ok(Array.isArray(def) && def.length === 8, 'getSopSteps 返回 8 步');
ok(def[0].t === '注入文风', '默认第一步标题正确');
ok(def[7].warn === true, '默认第八步 warn=true');

console.log('\n[2] 编辑步骤后保存并读回');
const edited = def.map(s => ({ ...s }));
edited[0].t = '注入文风（自定义）';
edited[0].d = '主灵魂 + 消痕 + 用户偏好';
edited[0].warn = true;
sandbox.saveSopSteps(edited);
const raw = sandbox.localStorage.getItem('wb_sopSteps');
ok(!!raw, 'wb_sopSteps 已写入');
const parsed = JSON.parse(raw);
ok(parsed[0].t === '注入文风（自定义）', '保存后标题已更新');
ok(parsed[0].warn === true, '保存后 warn 已更新');
const again = sandbox.getSopSteps();
ok(again[0].t === '注入文风（自定义）', 'getSopSteps 读到自定义版本');

console.log('\n[3] 重置回默认');
sandbox.resetSopSteps();
ok(sandbox.localStorage.getItem('wb_sopSteps') === null, '重置后 wb_sopSteps 被删除');
const afterReset = sandbox.getSopSteps();
ok(afterReset[0].t === '注入文风', '重置后回到默认标题');
ok(afterReset.length === 8, '重置后仍是 8 步');

console.log('\n[4] 静态检查：列表可编辑 + 生成 SOP 按当前步骤');
ok(src.indexOf('data-sop-save') !== -1, 'app.js 有保存按钮标识');
ok(src.indexOf('#btnSopReset') !== -1, 'app.js 绑定重置按钮');
ok(src.indexOf('getSopSteps()') !== -1 && src.indexOf('sopHeader') !== -1, '生成 SOP 提示词使用当前步骤');
ok(src.indexOf('已按当前 SOP 步骤注入') !== -1, '弹窗标题反映当前步骤');

console.log('\n结果：' + pass + ' 通过 / ' + fail + ' 失败');
process.exit(fail ? 1 : 0);
