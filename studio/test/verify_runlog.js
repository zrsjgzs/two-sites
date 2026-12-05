/* 回归：运行日志（P2 工程可观测）
   覆盖：runLog 对象行为 / logGenCall / renderRunLog / runAll+batchRun 调用点挂钩（静态）
   运行：node test/verify_runlog.js [app.js 路径] */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const appPath = process.argv[2] || path.join(__dirname, '..', 'app.js');
const src = fs.readFileSync(appPath, 'utf8');
const htmlPath = path.join(path.dirname(appPath), 'index.html');
const htmlSrc = fs.existsSync(htmlPath) ? fs.readFileSync(htmlPath, 'utf8') : '';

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
  localStorage: {
    _data: {},
    getItem(k) { return this._data[k] !== undefined ? this._data[k] : null; },
    setItem(k, v) { this._data[k] = String(v); },
    removeItem(k) { delete this._data[k]; },
  },
  S: { works: [] },
  toast: () => {},
  confirm: () => true,
  setTimeout: () => 0,
  downloadFile: () => {},
  $: sel => { if (!sandbox._els[sel]) sandbox._els[sel] = { id: sel, innerHTML: '', textContent: '', value: '' }; return sandbox._els[sel]; },
  _els: {},
};
sandbox.esc = s => String(s || '').replace(/[&<"]/g, c => ({ '&': '&amp;', '<': '&lt;', '"': '&quot;' }[c]));
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

/* ---- 提取 runLog 对象 ---- */
const reRunLog = /\bconst\s+runLog\s*=\s*\{[\s\S]*?\n\};/;
const m = src.match(reRunLog);
ok(!!m, '提取到 runLog 对象');
if (m) {
  const injected = m[0].replace('const runLog =', 'globalThis.runLog =');
  vm.runInContext(injected, sandbox);
}

const runLog = sandbox.runLog;

console.log('\n[1] runLog.list 默认空');
ok(Array.isArray(runLog.list()) && runLog.list().length === 0, '初始日志为空数组');

console.log('\n[2] runLog.push 写入 + 上限 100');
for (let i = 0; i < 5; i++) runLog.push({ step: '灵感', scope: 'runAll', ts: Date.now() });
const l1 = runLog.list();
ok(l1.length === 5, '推 5 条后共 5 条');
ok(l1[0].step === '灵感', '最新在前');
for (let i = 0; i < 120; i++) runLog.push({ step: 'X' + i, ts: Date.now() });
ok(runLog.list().length === 100, '超过 100 条后仍保留 100');

console.log('\n[3] runLog.clear 清空');
runLog.clear();
ok(runLog.list().length === 0, '清空后为空');

console.log('\n[4] logGenCall 静态：runAll / batchRun 调用点都挂钩');
// runAll 调用点：logGenCall({ scope: 'runAll', ... })
ok(src.includes("scope: 'runAll', step: st.label"), 'runAll 调用点传 scope=runAll + step');
ok(src.includes("scope: 'batchRun', step: st.label"), 'batchRun 调用点传 scope=batchRun + step');
// 两处都记录 promptChars / model / ok / ms
ok((src.match(/logGenCall\(\{[\s\S]*?scope: 'runAll'[\s\S]*?promptChars/g) || []).length >= 1, 'runAll 记录 promptChars');
ok((src.match(/logGenCall\(\{[\s\S]*?scope: 'batchRun'[\s\S]*?promptChars/g) || []).length >= 1, 'batchRun 记录 promptChars');

console.log('\n[5] renderRunLog 可调用 + 空态渲染（静态断言函数体逻辑）');
// renderRunLog 函数体含嵌套箭头函数 }，用「到 \n}(function bindRunLogButtons」前的边界精确截取
const mR = src.match(/function\s+renderRunLog\s*\(\s*\)\s*\{[\s\S]*?\n\}(?=\s*\(function bindRunLogButtons)/);
ok(!!mR, '提取到 renderRunLog');
ok(mR && mR[0].includes('暂无日志'), '函数体含空态提示文案');
ok(mR && mR[0].includes('runLogList'), '函数体引用 runLogList 容器');
if (mR) {
  vm.runInContext(mR[0] + '\nglobalThis.renderRunLog = renderRunLog;', sandbox);
}
sandbox._els['runLogList'] = { id: 'runLogList', innerHTML: '', textContent: '', value: '' };
sandbox.runLog.clear();
ok(typeof sandbox.renderRunLog === 'function', 'renderRunLog 已注入且可调用');

console.log('\n[6] UI 静态：知识中枢有运行日志面板 + 三按钮');
ok(htmlSrc.includes('id="runLogList"'), 'index.html 有 runLogList 容器');
ok(htmlSrc.includes('id="btnRunLogRefresh"'), 'index.html 有刷新按钮');
ok(htmlSrc.includes('id="btnRunLogExport"'), 'index.html 有导出按钮');
ok(htmlSrc.includes('id="btnRunLogClear"'), 'index.html 有清空按钮');
ok(src.includes('bindRunLogButtons') || src.includes('btnRunLogRefresh'), 'app.js 绑定日志按钮');
ok(src.includes('renderRunLog') && src.includes('renderBakSnapshots'), '进知识中枢时渲染日志');

console.log('\n结果：' + pass + ' 通过 / ' + fail + ' 失败');
process.exit(fail ? 1 : 0);
