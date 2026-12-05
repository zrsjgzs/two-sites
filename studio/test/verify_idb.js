/* 回归：IndexedDB 分片大键（双写 localStorage + IndexedDB，装不下时降级标记）
   覆盖：isLargeKey / DB.set 双写 / DB.get 标记 / writeBackData 恢复 / collectBackup 静态
   运行：node test/verify_idb.js [app.js 路径] */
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

/* ---- 提取各块 ---- */
function extractRe(re) { const m = src.match(re); return m ? m[0] : null; }

const LARGE = extractRe(/\bconst\s+LARGE_KEY_THRESHOLD\s*=\s*[\s\S]*?;/);
const ISLARGE = extractRe(/function\s+isLargeKey\s*\([\s\S]*?\n\}/);
const DB_BLOCK = extractRe(/\bconst\s+DB\s*=\s*\{[\s\S]*?_syncCache[\s\S]*?\};/);
const DB_GET_SET = extractRe(/DB\.get\s*=\s*function[\s\S]*?\n\};\nDB\.set\s*=\s*function[\s\S]*?\n\};/);
const WRITEBACK = extractRe(/function\s+writeBackData\s*\([\s\S]*?\n\}/);

ok(!!LARGE, '提取到 LARGE_KEY_THRESHOLD');
ok(!!ISLARGE, '提取到 isLargeKey');
ok(!!DB_BLOCK, '提取到 DB 基础对象');
ok(!!DB_GET_SET, '提取到 DB.get / DB.set 同步包装');
ok(!!WRITEBACK, '提取到 writeBackData');

/* ---- mock 环境 ---- */
const builtIns = {
  String, Number, Array, Object, Map, Set, Symbol, Function,
  Date, Math, JSON, RegExp, Error, TypeError, RangeError,
  isNaN, isFinite, parseInt, parseFloat, clearTimeout, clearInterval,
  Promise, Proxy, Reflect,
};

// 可设 quota 上限的 localStorage mock（验证装不下时降级标记）
function makeLocalStorage(quotaBytes) {
  const store = {};
  let used = 0;
  return {
    _store: store,
    getItem(k) { return store[k] !== undefined ? store[k] : null; },
    setItem(k, v) {
      const s = String(v);
      if (store[k] === s) return;
      const delta = s.length - (store[k] ? store[k].length : 0);
      if (quotaBytes !== Infinity && used + delta > quotaBytes && !store[k]) {
        throw new Error('QuotaExceededError');
      }
      used += delta; store[k] = s;
    },
    removeItem(k) { delete store[k]; },
    key(i) { return Object.keys(store)[i] || null; },
    get length() { return Object.keys(store).length; },
  };
}
// 内存版 IndexedDB mock（验证大键写进 IDB）
function makeIDBStore() {
  const store = {};
  return { _store: store };
}

const sandbox = {
  console,
  ...builtIns,
  localStorage: makeLocalStorage(Infinity),
  _idbStore: makeIDBStore(),
  S: { works: [] },
  toast: () => {},
  confirm: () => true,
  setTimeout: () => 0,
  location: { reload: () => {} },
  $: (sel) => { if (!sandbox._els[sel]) sandbox._els[sel] = { id: sel, innerHTML: '', textContent: '', value: '' }; return sandbox._els[sel]; },
  _els: {},
};
sandbox.esc = s => String(s || '').replace(/[&<"]/g, c => ({ '&': '&amp;', '<': '&lt;', '"': '&quot;' }[c]));
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

// 注入 IDB（走内存 _idbStore）+ 各提取块（const 改挂 globalThis，VM 块级作用域不外泄）
const idbInject = `
globalThis.IDB = {
  db: null, name: 'workbuddy-studio', version: 1,
  _store: globalThis._idbStore._store,
  open() { return Promise.resolve(this); },
  async get(k) { return this._store[k] !== undefined ? this._store[k] : null; },
  async set(k, v) { this._store[k] = v; },
  async del(k) { delete this._store[k]; }
};
`;
let largeBlock = LARGE ? LARGE.replace('const LARGE_KEY_THRESHOLD', 'globalThis.LARGE_KEY_THRESHOLD') : '';
let isLargeBlock = ISLARGE || '';
let dbBlock = DB_BLOCK ? DB_BLOCK.replace('const DB =', 'globalThis.DB =') : '';
let dbGetSet = DB_GET_SET || '';
vm.runInContext(idbInject + '\n' + largeBlock + '\n' + isLargeBlock + '\n' + dbBlock + '\n' + dbGetSet, sandbox);

// 注入 writeBackData
if (WRITEBACK) vm.runInContext(WRITEBACK, sandbox);

const DB = sandbox.DB;
const isLargeKey = sandbox.isLargeKey;
const IDB = sandbox.IDB;

console.log('\n[1] isLargeKey 判定');
ok(!isLargeKey('apiCfg', 'x'.repeat(2 * 1024 * 1024)), 'apiCfg 非大键（不在白名单）');
ok(!isLargeKey('routeCfg', 'x'.repeat(2 * 1024 * 1024)), 'routeCfg 非大键');
ok(!isLargeKey('works', []), 'works 小值非大键');
const bigWorks = { id: 'w', t: 'x'.repeat(1100 * 1024) };
ok(isLargeKey('works', bigWorks) === true, 'works 超 1MB 判大键');
ok(isLargeKey('constByWork', { a: 'x'.repeat(1200 * 1024) }) === true, 'constByWork 超阈值判大键');

const flush = () => new Promise(r => setTimeout(r, 0));

(async () => {
console.log('\n[2] DB.set 大键双写（localStorage 装得下）');
// 用真正 >1MB 的 works 触发大键分支
const bigWorks2 = [{ id: 'w1', t: 'x'.repeat(1100 * 1024), chapters: [] }];
ok(isLargeKey('works', bigWorks2), 'bigWorks2 判为大键（>1MB）');
DB.set('works', bigWorks2);
await flush(); // 等 IDB.set 异步完成
ok(sandbox.localStorage.getItem('wb_works') === JSON.stringify(bigWorks2), 'localStorage 存了完整值（双写，装得下）');
ok(sandbox._idbStore._store['wb_works'] === JSON.stringify(bigWorks2), 'IndexedDB 也存了完整值（双写）');

console.log('\n[3] DB.get 大键（localStorage 有完整值）');
const gotWorks = DB.get('works', null);
ok(JSON.stringify(gotWorks) === JSON.stringify(bigWorks2), '同步读回完整值');

console.log('\n[4] 装不下时降级：localStorage quota 限制，完整值装不下但标记装得下');
sandbox.localStorage = makeLocalStorage(1000); // 1KB 配额：完整 1.1MB 装不下，标记 500 字装得下
const hugeWorks = [{ id: 'w1', t: 'x'.repeat(1100 * 1024) }];
ok(isLargeKey('works', hugeWorks), 'hugeWorks 判为大键');
DB.set('works', hugeWorks);
await flush();
const marker = sandbox.localStorage.getItem('wb_works::idb');
ok(!!marker, '完整值装不下时写了 ::idb 标记（小副本）');
ok(sandbox.localStorage.getItem('wb_works') === null, '装不下时 wb_works 键本身未写入（setItem 抛异常被 catch）');
ok(sandbox._idbStore._store['wb_works'] === JSON.stringify(hugeWorks), 'IndexedDB 存了完整值（权威副本）');

console.log('\n[5] DB.get 大键（localStorage 只有标记）→ 返回占位');
const gotMarker = DB.get('works', 'DEF');
ok(gotMarker && gotMarker.__idb === 'wb_works::idb', '返回占位 {__idb}');

console.log('\n[6] writeBackData 恢复：大键完整值直接写 localStorage（同步副本）');
sandbox.localStorage = makeLocalStorage(Infinity);
sandbox.localStorage.setItem('wb_works::idb', 'x'.repeat(500)); // 模拟标记残留
// writeBackData 传入完整值（模拟备份恢复场景）
const backupWorks = [{ id: 'w2', title: '恢复的书', chapters: [{ id: 'c1', draft: '正文' }] }];
sandbox.writeBackData({ 'wb_works': JSON.stringify(backupWorks), 'wb_other': 'plain' });
ok(sandbox.localStorage.getItem('wb_works') === JSON.stringify(backupWorks), '大键完整值写回 localStorage');
ok(sandbox.localStorage.getItem('wb_other') === 'plain', '小键正常写回');
ok(sandbox.localStorage.getItem('wb_nonworkbuddy') === null, '非 wb_ 前缀键不写回');

console.log('\n[7] collectBackup 静态：IndexedDB 扫描 + 隐私排除');
ok(src.includes("if (typeof indexedDB !== 'undefined')"), 'collectBackup 有 IndexedDB 扫描分支');
ok(src.includes("k !== 'wb_agnesKey' && k !== 'wb_apiCfg'"), 'collectBackup 排除含 Key 的配置');
ok(src.includes("k !== 'wb_routeCfg' && k !== 'wb_splitCfg'"), 'collectBackup 排除分工/拆解 Key');

console.log('\n结果：' + pass + ' 通过 / ' + fail + ' 失败');
process.exit(fail ? 1 : 0);
})();
