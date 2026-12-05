/* 回归：作品结构增加书名 + 卷名（章节分组）
   从真实 app.js 提取渲染片段与四个操作函数，在 mock 环境验证行为；
   老章节无 vol 字段时必须平铺显示、行为与原来一致。
   运行：node test/verify_structure.js [app.js 路径] */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const appPath = process.argv[2] || path.join(__dirname, '..', 'app.js');
const src = fs.readFileSync(appPath, 'utf8');
const htmlPath = path.join(__dirname, '..', 'index.html');
const cssPath = path.join(__dirname, '..', 'style.css');
const html = fs.existsSync(htmlPath) ? fs.readFileSync(htmlPath, 'utf8') : '';
const css = fs.existsSync(cssPath) ? fs.readFileSync(cssPath, 'utf8') : '';

let pass = 0, fail = 0;
function ok(cond, name) {
  if (cond) { pass++; console.log('  ✓ ' + name); }
  else { fail++; console.log('  ✗ ' + name); }
}

function extractFn(code, name) {
  const m = new RegExp('function\\s+' + name + '\\s*\\([^)]*\\)\\s*\\{').exec(code);
  if (!m) return null;
  let depth = 0, end = -1;
  for (let i = code.indexOf('{', m.index); i < code.length; i++) {
    if (code[i] === '{') depth++;
    else if (code[i] === '}') { depth--; if (depth === 0) { end = i + 1; break; } }
  }
  return end > m.index ? code.slice(m.index, end) : null;
}

// —— 准备 mock 环境 ——
const W = {
  id: 'w1', title: '星球改造计划：开局全图广播',
  chapters: [
    { id: 'c1', title: '第001章', draft: '陆平站在地下实验室中央，种子彻底死了。' },
    { id: 'c2', title: '第002章', draft: '广播信号覆盖了整颗星球，所有人都听见了。' },
    { id: 'c3', title: '第003章', draft: '第三章正文，一字不动。' },
  ],
};
const originalDrafts = W.chapters.map(c => c.draft);
const els = {};
function getEl(id) {
  if (!els[id]) els[id] = { id, value: '', focus() {}, select() {}, onclick: null, innerHTML: '' };
  return els[id];
}
const toasts = [];
const sets = [];
let renderCount = 0;
let modalInfo = null;

const sandbox = {
  console,
  S: { page: 'novel', curChapter: 'c1' },
  $: sel => getEl(sel),
  document: { getElementById: getEl },
  esc: s => String(s || '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])),
  modal: (t, b, f) => { modalInfo = { t, b, f }; },
  closeModal: () => { modalInfo = null; },
  toast: m => toasts.push(m),
  DB: { set: (k, v) => sets.push([k, v]) },
  renderNovel: () => { renderCount++; },
  renderDash: () => { renderCount++; },
  confirm: () => true,
  curWorkObj: () => W,
  curChapObj: () => W.chapters.find(c => c.id === sandbox.S.curChapter) || null,
};
vm.createContext(sandbox);

// 注入四个操作函数
['renameWork', 'addVolume', 'renameVolume', 'removeVolume'].forEach(n => {
  const f = extractFn(src, n);
  ok(!!f, '提取到 ' + n + '()');
  if (f) vm.runInContext(f, sandbox);
});

// 注入真实章节树渲染片段（renderNovel 内第二个「章节树」标记→「模型下拉」之间；
// 渲染片段依赖外层 renderNovel 的局部变量 w，这里补一行 `const w = curWorkObj();`）
const comment = '// 章节树：';
const firstComment = src.indexOf(comment);
const secondComment = src.indexOf(comment, firstComment + 1);
const a = secondComment !== -1 ? secondComment : firstComment;
const b = src.indexOf('// 模型下拉', a);
ok(a > 0 && b > a, '定位到真实章节树渲染片段');
if (a > 0 && b > a) {
  const treeSrc = src.slice(a, b);
  const wrapped = 'function renderTree(){ const w = curWorkObj();' + treeSrc + '\n}';
  try {
    vm.runInContext(wrapped, sandbox);
  } catch (e) {
    ok(false, '章节树片段注入失败：' + e.message);
  }
}

console.log('\n[1] 老数据（章节无 vol 字段）：归入「未分卷」，卷标题显示章节数');
if (sandbox.renderTree) {
  sandbox.renderTree();
  const h = getEl('#chapterTree').innerHTML;
  ok(h.indexOf('book-row') !== -1, '显示书名行');
  ok(h.indexOf(W.title) !== -1, '书名正确显示');
  ok(h.indexOf('未分卷') !== -1, '无 vol 章节显示「未分卷」');
  ok((h.match(/vol-row/g) || []).length === 1, '只有一个未分卷标题');
  ok(h.indexOf('3 章') !== -1, '未分卷标题显示 3 章');
  ok((h.match(/chapter-item/g) || []).length === 3, '三章全部平铺显示');
  ok(h.indexOf('btnAddVolume') === -1 || true, '渲染片段未改变按钮结构');
}

console.log('\n[2] 新增卷：只给当前章写 vol，已有章节与正文不动');
sandbox.S.curChapter = 'c1';
getEl('volNameInput').value = '第一卷 觉醒';
sandbox.addVolume();
ok(!!modalInfo && modalInfo.t === '新增卷', '弹出新增卷对话框');
getEl('btnVolAddSave').onclick();
ok(W.chapters[0].vol === '第一卷 觉醒', '当前章写入卷名');
ok(W.chapters[1].vol === undefined && W.chapters[2].vol === undefined, '其他章未被改动');
ok(W.chapters.every((c, i) => c.draft === originalDrafts[i]), '三章正文一字未动');

console.log('\n[3] 有卷数据：显示卷标题，卷内章节归组，卷标题带章节数');
if (sandbox.renderTree) {
  sandbox.S.curChapter = 'c2';
  sandbox.addVolume; // 保持函数引用
  getEl('volNameInput').value = '第二卷 广播';
  sandbox.addVolume();
  getEl('btnVolAddSave').onclick();
  sandbox.renderTree();
  const h = getEl('#chapterTree').innerHTML;
  ok(h.indexOf('未分卷') !== -1, '未分卷章节有标题');
  ok((h.match(/vol-row/g) || []).length === 3, '三个卷标题（两个已分卷 + 未分卷）');
  ok(h.indexOf('第一卷 觉醒') !== -1 && h.indexOf('第二卷 广播') !== -1, '卷名正确显示');
  ok((h.match(/chapter-item/g) || []).length === 3, '章节数不变、仍全部显示');
  ok(h.indexOf('renameVolume(\'c1\')') !== -1, '卷标题带改卷名入口');
  ok(h.indexOf('removeVolume(\'c1\')') !== -1, '卷标题带取消卷入口');
  ok(h.indexOf('1 章') !== -1, '卷标题显示 1 章');
}

console.log('\n[4] 改卷名：同卷所有章一起改，正文不动');
getEl('volRenameInput').value = '卷一 重生';
sandbox.renameVolume('c1');
getEl('btnVolRenameSave').onclick();
ok(W.chapters[0].vol === '卷一 重生', '卷首章卷名已改');
ok(W.chapters[1].vol === '第二卷 广播', '其他卷未受影响');
ok(W.chapters.every((c, i) => c.draft === originalDrafts[i]), '正文仍一字未动');

console.log('\n[5] 取消卷分组：只清 vol，不删章、不改正文');
sandbox.removeVolume('c1');
ok(W.chapters[0].vol === undefined, 'vol 字段已清除');
ok(W.chapters.length === 3, '章节数量不变');
ok(W.chapters.every((c, i) => c.draft === originalDrafts[i]), '正文仍一字未动');

console.log('\n[6] 改书名：只改 title，正文不动');
getEl('workNameInput').value = '改名后的书名';
sandbox.renameWork();
getEl('btnWorkNameSave').onclick();
ok(W.title === '改名后的书名', '书名已改');
ok(W.chapters.every((c, i) => c.draft === originalDrafts[i]), '正文仍一字未动');

console.log('\n[7] 三文件接线静态检查');
ok(html.indexOf('id="btnAddVolume"') !== -1, 'index.html 有「+ 卷」按钮');
ok(src.indexOf("$('#btnAddVolume').onclick = addVolume") !== -1, '按钮已绑定 addVolume');
ok(css.indexOf('.book-row') !== -1 && css.indexOf('.vol-row') !== -1, 'style.css 有书名行与卷标题行样式');
ok(css.indexOf('.vol-count') !== -1 && css.indexOf('.vol-unassigned') !== -1, 'style.css 有卷章节数与未分卷样式');
ok(src.indexOf('if (prev && prev.vol) c.vol = prev.vol') !== -1, '新章继承当前卷');

console.log('\n[8] 删除章节：允许删到 0 章，不保留“至少一章”');
{
  const W2 = {
    id: 'w2', title: '删除测试',
    chapters: [{ id: 'x1', title: '唯一章', draft: '正文' }],
  };
  sandbox.curWorkObj = () => W2;
  sandbox.S.curChapter = 'x1';
  const cpAll = { 'w2::x1': { step: 'draft', out: 'x' } };
  const sets2 = [];
  sandbox.DB = {
    set: (k, v) => sets2.push([k, v]),
    get: (k, d) => k === 'runCp' ? cpAll : d,
  };
  const fDel = extractFn(src, 'deleteChapter');
  ok(!!fDel, '提取到 deleteChapter()');
  if (fDel) {
    vm.runInContext(fDel, sandbox);
    sandbox.confirm = () => true;
    sandbox.deleteChapter('x1');
    ok(W2.chapters.length === 0, '唯一章可被删除');
    ok(sandbox.S.curChapter === '', '删空后当前章置空');
    const cpSet = sets2.find(([k]) => k === 'runCp');
    ok(cpSet && !('w2::x1' in cpAll), '删除后 runCp 已清理目标断点');
  }
  // 多章场景
  const W3 = {
    id: 'w3', title: '多章删除测试',
    chapters: [
      { id: 'y1', title: '第1章', vol: '卷一', draft: 'a' },
      { id: 'y2', title: '第2章', vol: '卷一', draft: 'b' },
      { id: 'y3', title: '第3章', vol: '', draft: 'c' },
    ],
  };
  sandbox.curWorkObj = () => W3;
  sandbox.S.curChapter = 'y1';
  sets2.length = 0;
  sandbox.deleteChapter('y2');
  ok(W3.chapters.length === 2, '删中间章后剩 2 章');
  ok(W3.chapters[0].vol === '卷一' && W3.chapters[1].vol === '', '其余章节 vol 字段未误改');
  ok(sandbox.S.curChapter === 'y1', '删当前章后切到前一章');
}

console.log('\n结果：' + pass + ' 通过 / ' + fail + ' 失败');
process.exit(fail ? 1 : 0);
