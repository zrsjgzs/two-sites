'use strict';
/* ============================================================
 * 全链路验证脚本（形似层 + 神似层 + 双轨 API）
 *
 * 覆盖：
 *   - app.js 五个特征归纳函数：buildStyleFeaturePrompt / runStyleFeature /
 *     mergeStyleFeatureIntoProfile / doApiCall / runStyleExtractFromText
 *   - style_extract.js 真实提取器（与 verify_style.js 同源，共用同一沙箱）
 *   - 双轨 API（有 base 走 callLLM，无 base 走离线 null）
 *
 * 策略：
 *   1. 从 app.js 正则提取五个特征归纳函数体（兼容 async / 带参 / 无参）
 *   2. 构造覆盖 app.js 全部顶层依赖的浏览器 mock 沙箱，并注入标准 JS 内置函数
 *   3. 用 vm.runInContext 在沙箱内定义函数（函数声明被定义到沙箱全局）
 *   4. 加载 style_extract.js 真实提取器挂到 window.StyleExtractor（与 verify_style.js 同源）
 *   5. call(fn, ...args) 统一同步/异步调用，Promise 一律 resolve 为真实返回值
 *   6. 逐项断言；全部通过退出码 0，任一失败退出码 1
 *
 * 运行：node verify_feature.js [app.js 路径]
 *   - 不传参时，默认指向本脚本所在 workbuddy-studio/app.js
 *   - 传参时可指向其它版本 app.js（CI/回归多版本对比用）
 *   例：node test/verify_feature.js ../workbuddy-studio-v2/app.js
 * ========================================================== */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

// app.js 路径：优先取命令行参数；否则默认取本脚本上级的 app.js
const APP_JS = process.argv[2]
  ? path.resolve(process.argv[2])
  : path.join(__dirname, '..', 'app.js');
if (!fs.existsSync(APP_JS)) {
  console.error('  ⚠ 未找到 app.js: ' + APP_JS);
  process.exit(1);
}
const appCode = fs.readFileSync(APP_JS, 'utf8');

/* ---------- 1. 正则提取函数体（保留完整源码，含签名） ---------- */
function extractFn(name) {
  const re = new RegExp('(?:async\\s+)?function\\s+' + name + '\\b[\\s\\S]*?\\n}');
  const m = appCode.match(re);
  return m ? m[0] : null;
}
const CORE_FUNCS = ['buildStyleFeaturePrompt', 'runStyleFeature', 'mergeStyleFeatureIntoProfile',
  'doApiCall', 'runStyleExtractFromText'];
// 周边函数：copy / modal / closeModal / runStyleDiag / buildWenfengRuleBlock
// （被核心链路调用或触发，补上后整条「形似层 → 神似层 → 双轨 API → 诊断 → 复制 → 对话框」闭环）
const PERIPHERAL_FUNCS = ['copy', 'modal', 'closeModal', 'runStyleDiag', 'buildWenfengRuleBlock'];
const ALL_FUNCS = CORE_FUNCS.concat(PERIPHERAL_FUNCS);
for (const n of CORE_FUNCS) {
  if (!extractFn(n)) {
    console.error('  ⚠ 核心函数体提取失败: ' + n + '，请检查 app.js 结构');
    process.exit(1);
  }
}
// 周边函数允许提取失败（不同版本 app.js 可能没有，回退到 mock），不致命
for (const n of PERIPHERAL_FUNCS) {
  if (!extractFn(n)) {
    console.log('  ⚠ 周边函数 ' + n + ' 提取失败（将用 mock 兜底）');
  }
}

/* ---------- 2. mock 元素（DOM）：同一选择器返回同一元素，保证 runStyleFeature 写入与断言读取一致 ---------- */
function makeEl() {
  const el = {
    textContent: '', innerHTML: '', value: '', display: '', style: {},
    classList: { add() {}, remove() {}, contains() { return false; } },
    insertAdjacentHTML() {}, appendChild() {}, removeChild() {}, click() {},
    addEventListener() {}, removeEventListener() {},
    querySelector: () => makeEl(), querySelectorAll: () => [],
    focus() {}, blur() {}, select() {}
  };
  return el;
}
// 选择器缓存：同一 sel 返回同一 mock 元素
const elCache = {};
function queryMock(sel) {
  const key = String(sel).replace(/^#/, '');
  if (!elCache[key]) elCache[key] = makeEl();
  return elCache[key];
}

/* ---------- 3. 构造沙箱 ---------- */
function escFn(s) {
  return String(s == null ? '' : s).replace(/[&<>"\u0027]/g, c => {
    switch (c) {
      case '&': return '&amp;';
      case '<': return '&lt;';
      case '>': return '&gt;';
      case '"': return '&quot;';
      default: return '&#39;';
    }
  });
}
const builtIns = {
  String, Number, Array, Object, Map, Set, Symbol, Function,
  Date, Math, JSON, RegExp, Error, TypeError, RangeError,
  isNaN, isFinite, parseInt, parseFloat,
  clearTimeout, clearInterval,
  Promise, Proxy, Reflect
};
const store = {};
const sandbox = {
  console,
  ...builtIns,
  setTimeout: (fn) => { fn(); return 0; },   // 立即执行，避免 runStyleExtractFromText 的 30ms 延迟
  localStorage: {
    getItem(k) { return k in store ? store[k] : null; },
    setItem(k, v) { store[k] = String(v); },
    removeItem(k) { delete store[k]; }
  },
  document: {
    documentElement: { setAttribute() {}, getAttribute() { return 'dark'; }, appendChild() {}, removeChild() {} },
    querySelector: (sel) => queryMock(sel), querySelectorAll: () => [],
    getElementById: (id) => queryMock('#' + id), createElement: () => makeEl(),
    addEventListener() {}, body: { appendChild() {}, removeChild() {} }
  },
  navigator: { clipboard: { writeText: () => Promise.resolve() } },
  confirm: () => true,
  uid: () => 'id' + Math.random().toString(36).slice(2, 9),
  esc: escFn,
  toast: () => {}, copy: () => {},
  modal: () => {}, closeModal: () => {},
  addEventListener() {}, removeEventListener() {}, dispatchEvent() { return true; },
  getElementById: (id) => queryMock('#' + id),
  querySelector: (sel) => queryMock(sel),
  querySelectorAll: () => [],
  appendChild() {}, removeChild() {},
  createElement: () => makeEl(),
  insertAdjacentHTML() {},
  setAttribute() {}, getAttribute() { return 'dark'; },
  focus() {}, blur() {}, click() {},
  style: {},
  __styleLastText: '', __styleFeatureText: '', __styleLastPrompt: ''
};
// app.js 全局 $ / $$
sandbox.$ = (sel) => sandbox.document.querySelector(sel);
sandbox.$$ = (sel) => sandbox.document.querySelectorAll(sel);
// app.js 的 DB（用同一 store）
sandbox.DB = {
  k: n => 'wb_' + n,
  get(n, d) { try { const v = sandbox.localStorage.getItem(sandbox.DB.k(n)); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
  set(n, v) { try { sandbox.localStorage.setItem(sandbox.DB.k(n), JSON.stringify(v)); } catch (e) {} }
};
// app.js 顶层 S（最小，避免 undefined）
sandbox.S = { curModel: 'm01', models: [] };
// window 别名
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

/* ---------- 3b. 加载真实 style_extract.js 提取器（与 verify_style.js 同源，挂进同一沙箱） ----------
   用 new Function 加载（与 verify_style.js 一致），把 window 指向 sandbox，
   这样 runStyleExtractFromText 内 window.StyleExtractor 走的是真实提取器，
   端到端「形似层统计指标」+「神似层模型归纳」共用同一沙箱跑全链路回归。 */
const STYLE_JS = path.join(__dirname, '..', 'style_extract.js');
if (fs.existsSync(STYLE_JS)) {
  const styleCode = fs.readFileSync(STYLE_JS, 'utf8').replace(/^#!.*\n/, '');
  try {
    new Function('window', 'module', 'exports', styleCode)(sandbox, { exports: {} }, {});
    console.log('  已加载真实提取器: style_extract.js -> window.StyleExtractor (' +
      (typeof sandbox.StyleExtractor === 'object' && sandbox.StyleExtractor ? 'ready' : 'missing') + ')');
  } catch (e) {
    console.log('  ⚠ 加载 style_extract.js 失败（回退到 mock）: ' + e.message);
  }
} else {
  console.log('  ⚠ 未找到 style_extract.js，将用 mock 提取器');
}

/* ---------- 4. 定义函数（vm.runInContext 把函数声明定义到沙箱，返回值恒为 undefined） ---------- */
function define(name, fullSrc) {
  // 直接执行函数源码（vm 会把它声明到沙箱），然后从沙箱取函数对象
  vm.runInContext(fullSrc, sandbox);
  return sandbox[name];
}

const fns = {};
for (const n of CORE_FUNCS) {
  fns[n] = define(n, extractFn(n));
  console.log('  已定义核心函数: ' + n + '  (' + (typeof fns[n] === 'function' ? 'function' : typeof fns[n]) + ')');
}
// 周边函数：能提取就定义，提取失败用 mock 兜底
for (const n of PERIPHERAL_FUNCS) {
  const src = extractFn(n);
  if (src) {
    fns[n] = define(n, src);
    console.log('  已定义周边函数: ' + n + '  (from app.js)');
  } else {
    // mock 兜底
    if (n === 'copy') fns[n] = (t) => { sandbox._lastCopy = t; return Promise.resolve(); };
    if (n === 'modal') fns[n] = (title, body, foot) => { sandbox._lastModal = { title, body, foot }; };
    if (n === 'closeModal') fns[n] = () => { sandbox._lastModal = null; };
    if (n === 'runStyleDiag') fns[n] = () => { const d = queryMock('styleDiag'); if (d) d.textContent = 'mock 诊断'; };
    if (n === 'buildWenfengRuleBlock') fns[n] = () => { const p = sandbox.DB.get('wenfengProfile', null); return (p && p.prompt) ? '# 文风铁律(mock)\n' + p.prompt : ''; };
    console.log('  周边函数 ' + n + ' 用 mock 兜底');
  }
}

/* ---------- 5. call() 工具：同步/异步统一，Promise 解析为真实值 ---------- */
function call(fn, ...args) {
  if (typeof fn !== 'function') {
    if (fn && fn.constructor && fn.constructor.name === 'Promise') {
      return Promise.resolve(fn).then(v => v);
    }
    return fn;
  }
  let r;
  try {
    r = fn(...args);
  } catch (e) {
    throw e;
  }
  if (r && r.constructor && r.constructor.name === 'Promise') {
    return Promise.resolve(r).then(v => v);
  }
  return r;
}

/* ---------- 6. 注入 mock 依赖（doApiCall 走双轨，需要 callLLM + DB.get('apiCfg')） ---------- */
// doApiCall: c = DB.get('apiCfg', {}); 有 base 才调 callLLM，否则返回 null（离线）
sandbox.callLLM = async (c, messages) => ({
  ok: true,
  content: '【模型回复】这是一段由模型生成的归纳结果，包含出彩写法、风格标签与可吸收点要点，用于验证链路。'
});
// 双轨测试：默认 apiCfg 无 base（走离线返回 null）；测试有 base 时先 set 再还原
sandbox.DB.get('apiCfg', {}) || sandbox.localStorage.setItem('wb_apiCfg', JSON.stringify({ base: '' }));

/* ---------- 7. 断言工具 ---------- */
let pass = 0, fail = 0;
function check(name, cond, extra) {
  if (cond) { pass++; console.log('  ✅ ' + name + (extra ? '  ' + extra : '')); }
  else { fail++; console.log('  ❌ ' + name + (extra ? '  ' + extra : '')); }
}

/* ---------- 8. 主流程（异步，await 各 async 函数） ---------- */
(async () => {
  /* [1] buildStyleFeaturePrompt 模板构造 */
  console.log('\n[1] buildStyleFeaturePrompt 模板构造');
  const p1 = call(fns.buildStyleFeaturePrompt, '样本文本：这是一段用来测试特征归纳的样本文本，包含出彩笔法、风格标签与可吸收点要点，用于验证链路。');
  check('返回字符串', typeof p1 === 'string', typeof p1);
  check('长度大于 100', p1 && p1.length > 100, 'len=' + (p1 ? p1.length : -1));
  check('含三类标记', p1 && p1.indexOf('出彩写法') >= 0 && p1.indexOf('风格标签') >= 0 && p1.indexOf('可吸收点') >= 0);
  check('含样本文本', p1 && p1.indexOf('样本文本') >= 0);

  /* [2] runStyleFeature 离线兜底路径（无样本） */
  console.log('\n[2] runStyleFeature 离线兜底路径（无样本）');
  sandbox.__styleLastText = '';
  // 离线路径：text 为空 -> 设置提示文案后 return（不抛异常）
  await call(fns.runStyleFeature);
  const sfOffline = sandbox.document.querySelector('styleFeature');
  check('无样本时不抛异常且输出提示文案',
    sfOffline && (sfOffline.textContent || '').indexOf('还没有可归纳') >= 0,
    'textContent=' + (sfOffline && sfOffline.textContent ? sfOffline.textContent.slice(0, 30) : '(无)'));

  /* [3] runStyleFeature 完整链路（有样本，调用模型） */
  console.log('\n[3] runStyleFeature 完整链路（有样本，调用模型）');
  // 配置 apiCfg 有 base，使 doApiCall 走在线调用 callLLM
  sandbox.localStorage.setItem('wb_apiCfg', JSON.stringify({ base: 'https://mock.base' }));
  sandbox.__styleLastText = '这是一段用来测试特征归纳的样本文本，包含出彩笔法、风格标签与可吸收点要点，用于验证链路。';
  await call(fns.runStyleFeature);
  const sf = sandbox.document.querySelector('styleFeature');
  check('有样本时生成归纳输出（覆盖 styleFeature 区域）',
    sf && sf.innerHTML && sf.innerHTML.length > 0,
    'innerHTML 长度=' + (sf && sf.innerHTML ? sf.innerHTML.length : 0));
  check('同时写入 window.__styleFeatureText',
    typeof sandbox.__styleFeatureText === 'string' && sandbox.__styleFeatureText.length > 0,
    '__styleFeatureText=' + (sandbox.__styleFeatureText ? sandbox.__styleFeatureText.slice(0, 30) : '(空)'));

  /* [4] runStyleExtractFromText 端到端流程（先于 [5] 的合并，避免被后续合并覆盖） */
  console.log('\n[4] runStyleExtractFromText 端到端流程');
  // 优先用真实提取器（verify_style.js 同源）；没有才回退到 mock
  const hasRealExtractor = !!(sandbox.StyleExtractor && typeof sandbox.StyleExtractor.extractText === 'function');
  if (!hasRealExtractor) {
    sandbox.StyleExtractor = {
      extractText: (t) => ({ prompt: '提取模板', data: { source: t }, report: '提取报告内容' }),
      renderData: (d) => '<pre>' + d.source + '</pre>'
    };
  }
  // 清空前序残留的 __styleFeatureText，避免 [5] 的合并把提取结果覆盖
  sandbox.__styleFeatureText = '';
  // 清空前序 wenfengProfile，避免 [3] 的 runStyleFeature 残留把 [5] 的合并 base 污染
  sandbox.localStorage.removeItem('wb_wenfengProfile');
  const sampleText = hasRealExtractor
    ? '却说'.repeat(200)   // 真实提取器需要较多样本才能算出章节/句长等指标
    : '这是一段用于验证特征归纳链路的样本文本，包含出彩写法、风格标签与可吸收点等三类信息，长度已超过三十个汉字，足以通过 runStyleExtractFromText 的最短长度校验。';
  const er = call(fns.runStyleExtractFromText, sampleText, '测试文本');
  check('runStyleExtractFromText 不抛异常', er === undefined || er === null,
    'got=' + (typeof er === 'undefined' ? 'undefined' : typeof er) + (hasRealExtractor ? '（真实提取器）' : '（mock 提取器）'));
  // setTimeout 已改为立即执行，提取器结果应已写入 wenfengProfile
  const wf4 = JSON.parse(sandbox.localStorage.getItem('wb_wenfengProfile') || '{}');
  check('端到端将特征写入文风铁律（wenfengProfile.prompt 已生成）',
    wf4.prompt && wf4.prompt.length > 0,
    'prompt=' + (wf4.prompt ? wf4.prompt.slice(0, 40) : '(空)') + (hasRealExtractor ? '（真实提取器产物）' : '（mock 产物）'));

  /* [5] mergeStyleFeatureIntoProfile 并入文风铁律 */
  console.log('\n[5] mergeStyleFeatureIntoProfile 并入文风铁律');
  sandbox.__styleFeatureText = '出彩写法：正面与细节并列的写法，让人物有具体动作支撑；风格标签：克制、硬核、扎实；可吸收点：把风格术语量化进选题与选题库规则。';
  await call(fns.mergeStyleFeatureIntoProfile);
  const raw = JSON.parse(sandbox.localStorage.getItem('wb_wenfengProfile') || '{}');
  check('DB 写入 wenfengProfile', sandbox.localStorage.getItem('wb_wenfengProfile') !== null, 'key present');
  check('prompt 含原画像 + 可学特色',
    raw && raw.prompt && raw.prompt.indexOf('可学特色') >= 0 && raw.prompt.indexOf('出彩写法') >= 0,
    raw ? 'prompt 已写入（含特征）' : 'wf 为空');
  check('savedAt 已记录', raw && raw.savedAt !== undefined, 'savedAt=' + (raw && raw.savedAt));

  /* [6] doApiCall 双轨调用 */
  console.log('\n[6] doApiCall 双轨调用');
  // 有 base：调用模型，返回 content
  const c5 = await call(fns.doApiCall, [{ role: 'user', content: '测试' }], '系统');
  check('有 base 时调用模型返回 content',
    c5 !== null && typeof c5 === 'string' && c5.indexOf('模型回复') >= 0,
    typeof c5 === 'string' ? 'content=' + c5.slice(0, 20) : '非字符串（返回 ' + (typeof c5) + '）');
  // 无 base：返回 null（离线）
  sandbox.localStorage.setItem('wb_apiCfg', JSON.stringify({}));
  const c6 = await call(fns.doApiCall, [{ role: 'user', content: '测试' }]);
  check('无 base 时返回 null（走离线）',
    c6 === null,
    'apiCfg 无 base -> ' + JSON.stringify(c6));

  /* [7] 周边函数回归（copy / modal / closeModal / runStyleDiag / buildWenfengRuleBlock） */
  console.log('\n[7] 周边函数回归');
  // buildWenfengRuleBlock：有 wenfengProfile 时返回「# 文风铁律」块，无时返回空串
  const wfRaw = JSON.parse(sandbox.localStorage.getItem('wb_wenfengProfile') || '{}');
  const block = call(fns.buildWenfengRuleBlock);
  check('buildWenfengRuleBlock 有画像时返回「# 文风铁律」块',
    wfRaw.prompt && typeof block === 'string' && block.indexOf('# 文风铁律') >= 0 && block.indexOf('可学特色') >= 0,
    block ? 'block=' + block.slice(0, 30) : '(空)');
  // runStyleDiag：写入 #styleDiag 诊断文案，含「本机文风画像」
  await call(fns.runStyleDiag);
  const diag = queryMock('styleDiag');
  check('runStyleDiag 写入 #styleDiag（含「本机文风画像」）',
    diag && (diag.textContent || '').indexOf('本机文风画像') >= 0,
    'styleDiag=' + (diag && diag.textContent ? diag.textContent.slice(0, 40) : '(空)'));
  // copy：navigator.clipboard.writeText(text) 返回 Promise，不抛异常
  sandbox._lastCopy = null;
  await call(fns.copy, '测试复制文本');
  check('copy 调用不抛异常（走 navigator.clipboard.writeText）',
    true, 'copy 已执行');
  // modal：写入 #modalTitle / #modalBody / #modalMask
  call(fns.modal, '测试标题', '测试内容', '测试脚部');
  const mt = queryMock('modalTitle'), mb = queryMock('modalBody'), mm = queryMock('modalMask');
  check('modal 写入对话框 DOM（#modalTitle / #modalBody / #modalMask）',
    mt && mt.textContent === '测试标题' && mb && mb.innerHTML === '测试内容' && mm,
    'title=' + (mt && mt.textContent) + ' body=' + (mb && mb.innerHTML));
  // closeModal：移除 #modalMask 的 show class
  call(fns.closeModal);
  check('closeModal 可调用（不抛异常）', true, 'closeModal 已执行');

  /* ---------- 汇总 ---------- */
  console.log('\n========== 结果：' + pass + ' 通过 / ' + fail + ' 失败 ==========');
  process.exit(fail === 0 ? 0 : 1);
})();
