'use strict';
/* 验证 buildPolishRuleBlock 瘦身效果：对比精简前后 prompt 体量 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const APP_DIR = 'E:\\.workbuddy\\吉祥\\创作工作台-快照1731\\workbuddy-studio';
const appCode = fs.readFileSync(path.join(APP_DIR, 'app.js'), 'utf8');
const dataCode = fs.readFileSync(path.join(APP_DIR, 'data.js'), 'utf8');

// 提取 buildPolishRuleBlock 函数体
function extractFn(name) {
  const re = new RegExp('(?:async\\s+)?function\\s+' + name + '\\b[\\s\\S]*?\\n}');
  return appCode.match(re)[0];
}

// 沙箱：注入 POLISH_CHECKLIST / POLISH_RECIPE_TEXT（从 data.js 提取）
const checkM = dataCode.match(/const POLISH_CHECKLIST = \[([\s\S]*?)\n\];/);
const recipeM = dataCode.match(/const POLISH_RECIPE_TEXT = `([\s\S]*?)`;/);
const POLISH_CHECKLIST = eval('[' + checkM[1] + '\n]');
const POLISH_RECIPE_TEXT = recipeM[1];

const store = {};
const sandbox = {
  console, String, Number, Array, Object, Math, JSON, Date,
  POLISH_CHECKLIST, POLISH_RECIPE_TEXT,
  localStorage: {
    getItem(k) { return k in store ? store[k] : null; },
    setItem(k, v) { store[k] = String(v); }
  },
  setTimeout: (fn) => { fn(); return 0; }
};
sandbox.DB = {
  k: n => 'wb_' + n,
  get(n, d) { try { const v = sandbox.localStorage.getItem(sandbox.DB.k(n)); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
  set(n, v) { try { sandbox.localStorage.setItem(sandbox.DB.k(n), JSON.stringify(v)); } catch (e) {} }
};
sandbox.window = sandbox; sandbox.globalThis = sandbox;
vm.createContext(sandbox);

vm.runInContext(extractFn('buildPolishRuleBlock'), sandbox);
const block = sandbox.buildPolishRuleBlock();

// 对比：原版的 16 条全量 + 100 条全量（粗算）
const oldCheckLines = [];
POLISH_CHECKLIST.forEach(g => (g.items || []).forEach(it => oldCheckLines.push('- 【' + it.t + '】' + it.q + ' 你必须：' + it.a)));
const oldBlock = '## 一、发布前消痕自检清单（16条，违反即重写）\n' + oldCheckLines.join('\n')
  + '\n\n## 二、人味配方 100 条（写作铁律，逐条照做）\n' + POLISH_RECIPE_TEXT;

console.log('===== 瘦身前后对比 =====');
console.log('原版（16 条 + 100 条全量）: ' + oldBlock.length + ' 字');
console.log('新版（10 条 + 30 条核心）: ' + block.length + ' 字');
const saved = oldBlock.length - block.length;
console.log('节省: ' + saved + ' 字（' + Math.round(saved / oldBlock.length * 100) + '%）');
console.log('');
console.log('===== 新版 buildPolishRuleBlock 产物预览 =====');
console.log(block.slice(0, 600) + '...');
