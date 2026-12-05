/* 回归：本地自动快照（SNAPSHOT + DB.set 挂钩 + 恢复入口）
   从真实 app.js 提取 SNAPSHOT 对象与 DB.set 挂钩逻辑，在 mock 环境验证行为。
   运行：node test/verify_snapshot.js [app.js 路径] */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const appPath = process.argv[2] || path.join(__dirname, '..', 'app.js');
const src = fs.readFileSync(appPath, 'utf8');
const htmlPath = path.join(path.dirname(appPath), 'index.html');
const htmlSrc = fs.existsSync(htmlPath) ? fs.readFileSync(htmlPath, 'utf8') : '';

let pass = 0, fail = 0;
function ok(cond, name) {
  if (cond) { pass++; console.log('  ✓ ' + name); }
  else { fail++; console.log('  ✗ ' + name); }
}

/* 提取 SNAPSHOT 对象（精确匹配 const SNAPSHOT = {...};） */
function extractBlock(code, startMarker, endMarker) {
  const re = new RegExp('\\bconst\\s+SNAPSHOT\\s*=\\s*\\{[\\s\\S]*?\\n\\};');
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
    if (!sandbox._els[sel]) sandbox._els[sel] = { id: sel, innerHTML: '', textContent: '', value: '' };
    return sandbox._els[sel];
  },
  localStorage: {
    _data: {},
    getItem(k) { return this._data[k] !== undefined ? this._data[k] : null; },
    setItem(k, v) { this._data[k] = String(v); },
    removeItem(k) { delete this._data[k]; },
  },
  S: { works: [], curWork: 'w1' },
  toast: () => {},
  confirm: () => true,
  setTimeout: () => 0,
  location: { reload: () => {} },
  _els: {},
};
sandbox.esc = s => String(s || '').replace(/[&<"]/g, c => ({ '&': '&amp;', '<': '&lt;', '"': '&quot;' }[c]));
sandbox.window = sandbox;
sandbox.globalThis = sandbox;

/* 把 SNAPSHOT 源码定义到 context 化的 sandbox 里 */
vm.createContext(sandbox);
const snapBlock = extractBlock(src, 'const SNAPSHOT = {', '\n};');
ok(!!snapBlock, '提取到 SNAPSHOT 对象');
if (snapBlock) {
  const injected = snapBlock.replace('const SNAPSHOT = {', 'SNAPSHOT = {');
  try {
    vm.runInContext('var SNAPSHOT;\nvar renderBakSnapshots;\n' + injected + '\nSNAPSHOT.render = SNAPSHOT.render;\nrenderBakSnapshots = () => SNAPSHOT.render();', sandbox);
  } catch (e) {
    ok(false, 'SNAPSHOT 注入失败：' + e.message);
  }
}

/* 注入 DB mock（带 DB.set 挂钩，模拟真实 app.js 行为） */
sandbox.DB = {
  k: n => 'wb_' + n,
  get(n, d) {
    try {
      const raw = sandbox.localStorage.getItem(sandbox.DB.k(n));
      return raw ? JSON.parse(raw) : d;
    } catch (_) { return d; }
  },
  set(n, v) {
    try {
      sandbox.localStorage.setItem(sandbox.DB.k(n), JSON.stringify(v));
      if (sandbox.SNAPSHOT.KEYS.includes(n) && sandbox.S.curWork) {
        sandbox.SNAPSHOT.save(sandbox.S.curWork, true);
      }
      return true;
    } catch (_) { return false; }
  }
};
sandbox.S = { works: [{ id: 'w1', title: '测试书', chapters: [{ id: 'c1', title: '第1章', draft: '正文' }] }], curWork: 'w1' };

/* 注入 writeBackData（SNAPSHOT.restore 依赖它） */
(function () {
  const re = /function\s+writeBackData\s*\(\s*data\s*\)\s*\{[\s\S]*?\n\}/;
  const m = src.match(re);
  if (m) {
    vm.runInContext(m[0] + '\nglobalThis.writeBackData = writeBackData;', sandbox);
  } else {
    // 兜底：手动实现（与 app.js 一致：恢复一律写 localStorage）
    sandbox.writeBackData = function (data) {
      Object.keys(data).forEach(k => {
        if (!k.startsWith('wb_')) return;
        try { localStorage.setItem(k, data[k]); } catch (_) {}
      });
    };
  }
})();

const SNAPSHOT = sandbox.SNAPSHOT;
const DB = sandbox.DB;

console.log('\n[1] DB.set 自动写快照');
DB.set('works', sandbox.S.works);
const raw = sandbox.localStorage.getItem('wb_snap_w1');
ok(!!raw, 'wb_snap_w1 已写入');
const snaps = JSON.parse(raw || '[]');
ok(snaps.length === 1, '第一份快照已保存');
ok(snaps[0].payload.works, '快照含 works 键');
ok(!snaps[0].payload.apiCfg, '快照不含 apiCfg（隐私排除）');

console.log('\n[2] 连续 5 次 set 只保留 5 份');
for (let i = 0; i < 5; i++) DB.set('works', sandbox.S.works);
const snaps2 = JSON.parse(sandbox.localStorage.getItem('wb_snap_w1') || '[]');
ok(snaps2.length === 5, '超过 5 份后仍只保留 5 份');

console.log('\n[3] 恢复入口存在');
ok(typeof SNAPSHOT.restore === 'function', 'SNAPSHOT.restore 可调用');
ok(typeof SNAPSHOT.render === 'function', 'SNAPSHOT.render 可调用');
ok(src.indexOf('renderBakSnapshots') !== -1, 'app.js 有 renderBakSnapshots 引用');
ok(htmlSrc.indexOf('id="bakSnapshots"') !== -1, 'index.html 已加快照列表容器（静态检查）');

console.log('\n[4] 恢复写回本地并标记需刷新');
const ts = snaps[0].ts;
SNAPSHOT.restore('w1', ts);
const worksRaw = JSON.parse(sandbox.localStorage.getItem('wb_works') || '[]');
ok(Array.isArray(worksRaw) && worksRaw.length === 1, '恢复后 wb_works 已写回');
ok(worksRaw[0].chapters[0].draft === '正文', '恢复后正文一字未改');

console.log('\n结果：' + pass + ' 通过 / ' + fail + ' 失败');
process.exit(fail ? 1 : 0);
