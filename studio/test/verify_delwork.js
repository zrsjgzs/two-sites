/* 回归：删除整部作品（作品级删除入口）
   从真实 app.js 提取 deleteWork，在 mock 环境验证：只删确认的那部、
   五处数据一次清干净、删当前作品正确切书、取消不删、其他作品正文不动。
   运行：node test/verify_delwork.js [app.js 路径] */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const appPath = process.argv[2] || path.join(__dirname, '..', 'app.js');
const src = fs.readFileSync(appPath, 'utf8');
const cssPath = path.join(__dirname, '..', 'style.css');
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

const f = extractFn(src, 'deleteWork');
ok(!!f, '从 app.js 提取到 deleteWork()');
if (!f) { console.log('\n结果：' + pass + ' 通过 / ' + fail + ' 失败'); process.exit(1); }

const W = [
  { id: 'wA', title: '要删的书', chapters: [
    { id: 'a1', draft: 'A书第一章正文' }, { id: 'a2', draft: 'A书第二章正文' }] },
  { id: 'wB', title: '保留的书', chapters: [{ id: 'b1', draft: 'B书正文一字不动' }] },
];
const B_DRAFT = W[1].chapters[0].draft;

function makeEnv(confirmAnswer, curWork) {
  const DBdata = {
    runCp: {
      'wA::a1': { step: 'draft' }, 'wA::a2': { step: 'outline' }, 'wB::b1': { step: 'beat' },
    },
  };
  const S = {
    works: JSON.parse(JSON.stringify(W)), curWork, page: 'dashboard', novelTab: 'draft',
    constByWork: { wA: { constitution: 'A宪法' }, wB: { constitution: 'B宪法' } },
    charByWork: { wA: ['A角色'], wB: ['B角色'] },
    loreByWork: { wA: ['A设定'], wB: ['B设定'] },
    curChapter: curWork === 'wA' ? 'a1' : 'b1',
  };
  const toasts = [], loaded = [];
  const env = {
    S,
    console,
    confirm: () => confirmAnswer,
    toast: m => toasts.push(m),
    saveChapterSilent: () => {},
    loadConstFromWork: id => loaded.push('const:' + id),
    loadCharFromWork: id => loaded.push('char:' + id),
    loadLoreFromWork: id => loaded.push('lore:' + id),
    renderDash: () => {},
    DB: {
      get: (k, def) => (k in DBdata ? DBdata[k] : def),
      set: (k, v) => { DBdata[k] = v; },
    },
    __db: DBdata, __toasts: toasts, __loaded: loaded,
  };
  vm.createContext(env);
  vm.runInContext(f, env);
  return env;
}

console.log('\n[1] 取消删除：什么都不动');
{
  const e = makeEnv(false, 'wB');
  e.deleteWork('wA');
  ok(e.S.works.length === 2, '作品数不变');
  ok(e.S.works[0].title === '要删的书', '目标作品还在');
  ok(e.__db.runCp['wA::a1'] !== undefined, '断点未被清');
  ok(e.S.constByWork.wA !== undefined, '宪法槽未被清');
}

console.log('\n[2] 删非当前作品：只删 wA，五处数据清干净，当前作品 wB 不动');
{
  const e = makeEnv(true, 'wB');
  e.deleteWork('wA');
  ok(e.S.works.length === 1 && e.S.works[0].id === 'wB', '只剩保留的书');
  ok(e.S.constByWork.wA === undefined && e.S.constByWork.wB, '只清 A 的宪法槽');
  ok(e.S.charByWork.wA === undefined && e.S.charByWork.wB, '只清 A 的角色槽');
  ok(e.S.loreByWork.wA === undefined && e.S.loreByWork.wB, '只清 A 的设定槽');
  ok(e.__db.runCp['wA::a1'] === undefined && e.__db.runCp['wA::a2'] === undefined, 'A 的全部断点已清');
  ok(e.__db.runCp['wB::b1'] !== undefined, 'B 的断点未受影响');
  ok(e.S.curWork === 'wB' && e.S.curChapter === 'b1', '当前作品/章未变');
  ok(e.S.works[0].chapters[0].draft === B_DRAFT, '保留作品正文一字未动');
  ok(e.__toasts.some(t => t.indexOf('已删除作品') === 0), '有删除成功提示');
}

console.log('\n[3] 删当前作品：切到第一本剩余作品，重新装载它的宪法/角色/设定');
{
  const e = makeEnv(true, 'wA');
  e.S.page = 'novel';
  e.deleteWork('wA');
  ok(e.S.curWork === 'wB', '当前作品切到 wB');
  ok(e.S.curChapter === 'b1', '当前章切到 wB 第一章');
  ok(e.__loaded.indexOf('const:wB') !== -1 && e.__loaded.indexOf('char:wB') !== -1 && e.__loaded.indexOf('lore:wB') !== -1, '三槽都重新装载了 wB');
  ok(e.S.works[0].chapters[0].draft === B_DRAFT, '切换后 B 书正文一字未动');
}

console.log('\n[4] 删最后一本：curWork/curChapter 置空，不留悬空指向');
{
  const e = makeEnv(true, 'wB');
  e.S.works = [{ id: 'wB', title: '最后一本', chapters: [{ id: 'b1', draft: '正文' }] }];
  e.deleteWork('wB');
  ok(e.S.works.length === 0, '作品已删光');
  ok(e.S.curWork === null && e.S.curChapter === null, '当前作品/章已置空');
}

console.log('\n[5] 静态检查：按钮 + stopPropagation + 样式');
ok(src.indexOf("class=\"work-del\" onclick=\"event.stopPropagation();deleteWork(") !== -1,
  '作品卡片有删除按钮且阻止冒泡（不会误打开作品）');
ok(css.indexOf('.work-card .work-del') !== -1, 'style.css 有删除按钮样式');
ok(src.indexOf("delete S.constByWork[id]") !== -1 && src.indexOf("delete S.charByWork[id]") !== -1
  && src.indexOf("delete S.loreByWork[id]") !== -1, '三份按作品分槽数据都删');
ok(src.indexOf("k.indexOf(id + '::') === 0") !== -1, '按 作品id:: 前缀清全部断点');

console.log('\n结果：' + pass + ' 通过 / ' + fail + ' 失败');
process.exit(fail ? 1 : 0);
