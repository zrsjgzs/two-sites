/* 回归：生成前模型体检（preRunModelCheck，P2 可观测增强）
   运行：node test/verify_modelcheck.js [app.js 路径] */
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
  Promise, Proxy, Reflect, URL,
};
const sandbox = {
  console,
  ...builtIns,
  fetch: async () => { throw new Error('网络不可达'); },
  localStorage: { _data: {}, getItem(k) { return this._data[k] !== undefined ? this._data[k] : null; }, setItem(k, v) { this._data[k] = String(v); }, removeItem(k) { delete this._data[k]; } },
  S: {},
  toast: m => { sandbox._toasts.push(m); },
  _toasts: [],
  confirm: () => true,
};
sandbox.esc = s => String(s || '').replace(/[&<"]/g, c => ({ '&': '&amp;', '<': '&lt;', '"': '&quot;' }[c]));
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

/* 提取 preRunModelCheck / probeModelCfg / isLocalEndpoint / ROUTE_CFG_STEPS / DB */
function extractFn(name) {
  const startIdx = src.indexOf('async function ' + name + '(');
  const s2 = startIdx !== -1 ? startIdx : src.indexOf('function ' + name + '(');
  if (s2 === -1) return null;
  let i = src.indexOf('{', s2), depth = 0, j = i;
  for (; j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}') { depth--; if (depth === 0) break; }
  }
  return src.slice(s2, j + 1);
}
const ROUTE = src.match(/\bconst\s+ROUTE_CFG_STEPS\s*=\s*\[[\s\S]*?\];/);
const isLocal = extractFn('isLocalEndpoint');
const probe = extractFn('probeModelCfg');
const preRun = extractFn('preRunModelCheck');
ok(!!preRun, '提取到 preRunModelCheck');
ok(!!isLocal, '提取到 isLocalEndpoint');
ok(!!probe, '提取到 probeModelCfg');
ok(!!ROUTE, '提取到 ROUTE_CFG_STEPS');

/* DB mock（routeCfg 可设） */
sandbox.DB = {
  k: n => 'wb_' + n,
  get(n, d) {
    const r = sandbox.localStorage.getItem('wb_' + n);
    return r !== null ? JSON.parse(r) : d;
  },
  set(n, v) { sandbox.localStorage.setItem('wb_' + n, JSON.stringify(v)); return true; }
};

/* 注入 */
/* 注入：先设 MODEL_ROUTE（ROUTE_CFG_STEPS 依赖它），再注入 ROUTE_CFG_STEPS */
vm.runInContext('globalThis.MODEL_ROUTE = {};', sandbox);
if (ROUTE) vm.runInContext(ROUTE[0].replace('const ROUTE_CFG_STEPS', 'globalThis.ROUTE_CFG_STEPS'), sandbox);
if (isLocal) vm.runInContext('globalThis.isLocalEndpoint = ' + isLocal.replace(/^async function isLocalEndpoint/, 'function').replace(/^function isLocalEndpoint/, 'function') + ';', sandbox);
if (probe) {
  // probeModelCfg 返回 async IIFE，注入时保留
  vm.runInContext('globalThis.probeModelCfg = ' + probe.replace(/^async function probeModelCfg/, 'function').replace(/^function probeModelCfg/, 'function') + ';', sandbox);
}
if (preRun) vm.runInContext('globalThis.preRunModelCheck = ' + preRun.replace(/^async function preRunModelCheck/, 'async function') + ';', sandbox);

(async () => {
console.log('\n[1] 未启用分工 → 不探测、不 toast');
sandbox.DB.set('routeCfg', { enabled: false });
await sandbox.preRunModelCheck();
ok(sandbox._toasts.length === 0, '未启用分工无提示');

console.log('\n[2] 启用分工 + 环节配本地端点（Ollama）→ 跳过本地、不 toast');
sandbox.DB.set('routeCfg', { enabled: true, beat: { base: 'http://localhost:11434', key: '', model: 'agnes' } });
sandbox._toasts = [];
await sandbox.preRunModelCheck();
ok(sandbox._toasts.length === 0, '本地端点跳过探测无提示');

console.log('\n[3] 启用分工 + 环节配云端连不通 → toast 提醒');
sandbox.DB.set('routeCfg', { enabled: true, beat: { base: 'https://api.example.com/v1', key: 'sk-x', model: 'agnes-2.5-flash' } });
sandbox._toasts = [];
await sandbox.preRunModelCheck();
ok(sandbox._toasts.length === 1, '云端连不通出 1 条提示');
ok(sandbox._toasts[0] && sandbox._toasts[0].includes('细纲'), '提示里含环节名「细纲」');
ok(sandbox._toasts[0] && /不可用|连不通/.test(sandbox._toasts[0]), '提示说明不可用');

console.log('\n[4] 静态：runAll / batchRun 入口都挂钩 preRunModelCheck');
ok(src.includes('if (typeof preRunModelCheck === \'function\') preRunModelCheck().catch(() => {})'), 'runAll 入口 fire-and-forget 调用');
ok(src.includes('await preRunModelCheck().catch(() => {})'), 'batchRun 入口 await 调用');
ok(src.includes('isLocalEndpoint(t.cfg.base)'), '只探云端端点（本地跳过）');

console.log('\n结果：' + pass + ' 通过 / ' + fail + ' 失败');
process.exit(fail ? 1 : 0);
})();
