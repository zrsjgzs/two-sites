/* 回归：正文生成自动带书名/章名标题（bug 修复）
   从真实 app.js 提取 ensureDraftHeading，验证行为；再静态确认两条生成路径都已接入。
   运行：node test/verify_heading.js [app.js 路径] */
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

// —— 从真实源码提取函数（vm 执行后函数落在 sandbox 全局）——
function extractFn(code, name) {
  const re = new RegExp('function\\s+' + name + '\\s*\\([^)]*\\)\\s*\\{');
  const m = re.exec(code);
  if (!m) return null;
  const start = m.index;
  let depth = 0, end = -1;
  for (let i = code.indexOf('{', start); i < code.length; i++) {
    if (code[i] === '{') depth++;
    else if (code[i] === '}') { depth--; if (depth === 0) { end = i + 1; break; } }
  }
  return end > start ? code.slice(start, end) : null;
}

const sandbox = { console };
vm.createContext(sandbox);
const fnSrc = extractFn(src, 'ensureDraftHeading');
ok(!!fnSrc, '从 app.js 提取到 ensureDraftHeading 函数');
if (fnSrc) vm.runInContext(fnSrc, sandbox);
const fn = sandbox.ensureDraftHeading;

const W = { title: '星球改造计划：开局全图广播' };
const C = { title: '第001章 死种' };
const BODY = '陆平站在地下实验室中央，四周弥漫着焦枯的气息。种子彻底死了。';

console.log('\n[1] 无标题正文 → 自动补书名 + 章名');
if (fn) {
  const r = fn(BODY, W, C);
  ok(typeof r === 'string', '返回字符串');
  ok(r.indexOf('# ' + W.title) === 0, '第一行是 "# 书名"');
  ok(r.indexOf('## ' + C.title) > 0, '含 "## 章名"');
  ok(r.indexOf(BODY) > 0, '正文主体完整保留、未被改动');
  ok(r.indexOf('# ' + W.title + '\n## ' + C.title) === 0, '书名与章名为连续两行标题');
}

console.log('\n[2] 已带标题正文 → 不重复添加');
if (fn) {
  const withHead = '# ' + W.title + '\n\n## ' + C.title + '\n\n' + BODY;
  const r = fn(withHead, W, C);
  ok(r === withHead, '已含书名+章名时原文一字不动返回');
  ok((r.match(new RegExp(W.title, 'g')) || []).length === 1, '书名只出现一次');
}

console.log('\n[3] 只有章名、无书名 → 只补书名');
if (fn) {
  const r = fn('## ' + C.title + '\n\n' + BODY, W, C);
  ok(r.indexOf('# ' + W.title) === 0, '补上了书名');
  ok((r.match(new RegExp(C.title, 'g')) || []).length === 1, '章名未重复');
}

console.log('\n[4] 空正文 / 无书名无章名 → 原样返回');
if (fn) {
  ok(fn('', W, C) === '', '空正文原样返回');
  ok(fn(BODY, {}, {}) === BODY, '无书名无章名时正文原样返回');
  ok(fn(null, W, C) === null, 'null 原样返回');
}

console.log('\n[5] 两条生成路径都已接入（静态检查）');
const callSites = src.split('\n').map((l, i) => ({ l, n: i + 1 }))
  .filter(x => x.l.indexOf('res.content = ensureDraftHeading') !== -1);
ok(callSites.length === 2, 'runAll + runBatch 两处调用（实际 ' + callSites.length + '）');
callSites.forEach(x => ok(x.l.indexOf("st.key === 'draft'") !== -1, '第 ' + x.n + ' 行仅对 draft 环节生效'));

console.log('\n结果：' + pass + ' 通过 / ' + fail + ' 失败');
process.exit(fail === 0 ? 0 : 1);
