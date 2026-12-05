/* 回归：本地质量门 + 模型连通性体检 + 长篇一致性注入
   运行：node test/verify_quality.js [app.js 路径] */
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

function extractFn(code, name) {
  const re = new RegExp('function\\s+' + name + '\\b[\\s\\S]*?\\n}');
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
      dataset: {}, classList: { add() {}, remove() {}, toggle() {} }, style: {}
    };
    return sandbox._els[sel];
  },
  $$: () => [],
  localStorage: {
    _data: {},
    getItem(k) { return this._data[k] !== undefined ? this._data[k] : null; },
    setItem(k, v) { this._data[k] = String(v); },
    removeItem(k) { delete this._data[k]; },
  },
  toast: () => {},
  confirm: () => true,
  fetch: async (url, opts) => ({
    ok: true, status: 200,
    json: async () => ({ data: [{ id: 'm1' }, { id: 'm2' }] }),
    text: async () => '',
    headers: new Map()
  }),
  _els: {},
};
sandbox.esc = s => String(s || '').replace(/[&<"]/g, c => ({ '&': '&amp;', '<': '&lt;', '"': '&quot;' }[c]));
sandbox.window = sandbox;
sandbox.globalThis = sandbox;

vm.createContext(sandbox);

/* 注入 localQualityCheck */
const qcSrc = extractFn(src, 'localQualityCheck');
ok(!!qcSrc, '提取到 localQualityCheck');
if (qcSrc) vm.runInContext(qcSrc, sandbox);

/* 注入 probeModelCfg / runModelHealthCheck（probeModelCfg 含嵌套 } 块，用大括号配对精确提取） */
function extractFnBalanced(code, name) {
  const anchor = 'function ' + name + '(';
  const startIdx = code.indexOf(anchor);
  if (startIdx === -1) return null;
  let i = code.indexOf('{', startIdx), depth = 0, j = i;
  for (; j < code.length; j++) {
    if (code[j] === '{') depth++;
    else if (code[j] === '}') { depth--; if (depth === 0) break; }
  }
  return code.slice(startIdx, j + 1);
}
const probeSrc = extractFnBalanced(src, 'probeModelCfg');
ok(!!probeSrc, '提取到 probeModelCfg');
if (probeSrc) vm.runInContext(probeSrc, sandbox);

const ROUTE_CFG_STEPS = [
  { key: 'idea', label: '灵感' },
  { key: 'outline', label: '大纲' },
  { key: 'beat', label: '细纲' },
  { key: 'draft', label: '正文' },
  { key: 'audit', label: '审计' },
  { key: 'revise', label: '修订' },
];
sandbox.ROUTE_CFG_STEPS = ROUTE_CFG_STEPS;
sandbox.DB = {
  k: n => 'wb_' + n,
  get(n, d) { try { const raw = sandbox.localStorage.getItem(sandbox.DB.k(n)); return raw !== null ? JSON.parse(raw) : d; } catch (_) { return d; } },
  set(n, v) { if (v === null) { sandbox.localStorage.removeItem(sandbox.DB.k(n)); return; } try { sandbox.localStorage.setItem(sandbox.DB.k(n), JSON.stringify(v)); } catch (_) {} }
};
sandbox.S = { constData: { foreshow: 'A伏笔：主角会失忆\nB伏笔：反派是内鬼', digests: '', characters: '' } };

console.log('\n[1] localQualityCheck 基本行为');
const c = { id: 'c1', title: '第1章', draft: '# 书名\n## 第1章\n这是一段正文。', targetWords: 100 };
const w = { id: 'w1', title: '测试书' };
const out = sandbox.localQualityCheck(w, c);
ok(out.indexOf('本地质检') !== -1, '输出含标题');
ok(out.indexOf('字数') !== -1, '含字数检查');
ok(out.indexOf('伏笔承接') !== -1, '含伏笔检查');
ok(out.indexOf('消痕扫描') !== -1, '含消痕扫描');

console.log('\n[2] probeModelCfg 对本地端点可用');
sandbox.localStorage.setItem('wb_apiCfg', JSON.stringify({ base: 'http://localhost:11434/v1', key: '', model: 'qwen' }));
(async () => {
  const r = await sandbox.probeModelCfg(sandbox.DB.get('apiCfg'));
  ok(r.ok === true, 'probe 成功');
  ok(r.modelCount === 2, '返回模型数量 2');

  console.log('\n[3] 长篇一致性注入（静态检查）');
  ok(src.indexOf('# 章节摘要链（滚动摘要，只取最近 3-5 章）') !== -1, '摘要链标注滚动');
  ok(src.indexOf('# 近期剧情（最近 ') !== -1, '注入近期剧情');
  ok(src.indexOf('# 待收伏笔（已埋未收，正文必须承接）') !== -1, '伏笔标注必须承接');

  console.log('\n[4] 模型体检（静态检查）');
  ok(src.indexOf('btnModelHealth') !== -1, 'app.js 有体检按钮绑定');
  ok(src.indexOf('modelHealthOut') !== -1, 'app.js 有体检结果容器');
  const html = fs.readFileSync(path.join(path.dirname(appPath), 'index.html'), 'utf8');
  ok(html.indexOf('btnModelHealth') !== -1, 'index.html 有体检按钮');

  console.log('\n[5] 一键跑完 / 连写 后触发本地质检（静态检查）');
  ok(src.indexOf('localQualityCheck(w, c)') !== -1, 'runAll 完成分支调 localQualityCheck');
  ok(src.indexOf('localQualityCheck(w, lastC)') !== -1, 'batchRun 完成分支调 localQualityCheck');

  console.log('\n结果：' + pass + ' 通过 / ' + fail + ' 失败');
  process.exit(fail ? 1 : 0);
})();
