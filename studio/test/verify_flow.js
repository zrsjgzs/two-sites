/* 回归：完整创作流串行编排（项目定性铁律）
   覆盖：① 四步严格串行 ② 上一步产出喂给下一步 ③ 断点续跑 ④ 无 Key 降级兜底不崩
   ⑤ 消痕铁律注入每一步 ⑥ 多模型分工按环节取配置
   运行：node test/verify_flow.js [app.js 路径] */
const fs = require('fs');
const path = require('path');
const appPath = process.argv[2] || path.join(__dirname, '..', 'app.js');
const src = fs.readFileSync(appPath, 'utf8');

let pass = 0, fail = 0;
function ok(cond, name, extra) {
  if (cond) { pass++; console.log('  ✓ ' + name); }
  else { fail++; console.log('  ✗ ' + name + (extra ? '  ' + extra : '')); }
}

/* 按“顶层 function/const 声明”边界截取函数体——避免大括号配对被模板字符串干扰 */
function sliceFn(name) {
  const i = src.indexOf('function ' + name + '(');
  if (i < 0) return '';
  const after = i + ('function ' + name).length;
  const m = src.slice(after).match(/\n(?:function|async function|const|let|var)\s+[A-Za-z_$]/);
  const end = m ? after + m.index : src.length;
  return src.slice(i, end);
}

console.log('=== 完整创作流串行编排回归 ===\n');

/* 1. 四步定义与顺序 */
const runStepsM = src.match(/const RUN_STEPS\s*=\s*\[([\s\S]*?)\];/);
ok(!!runStepsM, 'RUN_STEPS 四步序列已定义');
if (runStepsM) {
  const keys = [...runStepsM[1].matchAll(/key\s*:\s*'([^']+)'/g)].map(m => m[1]);
  ok(keys.join(',') === 'idea,outline,beat,draft',
    '四步顺序 = 灵感→大纲→细纲→正文（当前：' + keys.join('→') + '）');
  ok(keys.length === 4, '恰好四步，不多不少');
}

/* 2. runAll 严格串行循环（无 Promise.all / 并发） */
const runAll = sliceFn('runAll');
ok(runAll.length > 3000, '提取到 runAll 完整函数体（' + runAll.length + ' 字符）');
ok(/for\s*\(let\s+i\s*=\s*startAt;\s*i\s*<\s*RUN_STEPS\.length;\s*i\+\+\)/.test(runAll),
  'runAll 用 for 循环按序推进（严格串行）');
ok(!/Promise\.all\s*\(/.test(runAll), 'runAll 内无 Promise.all（非并发编排）');
ok(!/\.map\s*\([\s\S]{0,80}callLLM/.test(runAll), 'runAll 未用 map 并发调用模型');
ok(/await\s+callLLM/.test(runAll), 'runAll 内 await 调用模型（逐个等待）');

/* 3. 上一步产出喂给下一步 */
ok(/if\s*\(prev\)\s*parts\.push\('# 上一步产出/.test(runAll),
  '把上一步产出注入下一步 prompt（串行喂给）');
ok(/RUN_STEPS\[i\s*-\s*1\]\.label/.test(runAll),
  '上一步产出标注来源环节名');
ok(/prev\s*=/.test(runAll), '每步产出回写 prev（链不中断）');

/* 4. 断点续跑 */
ok(/startAt/.test(runAll) && /runCp|断点/.test(runAll), 'runAll 含断点续跑逻辑');
ok(/allDone/.test(runAll), '全部完成时识别 allDone');
ok(/delete\s+cpCur\[cpKey\]/.test(src) && /DB\.set\('runCp',\s*cpCur\)/.test(src),
  '全部完成后清除该章断点并落盘');

/* 5. 消痕铁律注入每一步（项目铁律：任何模型绕不过） */
ok(/buildPolishRuleBlock\(\)/.test(runAll), '每一步都注入消痕铁律');
ok(/const polishRule\s*=\s*buildPolishRuleBlock\(\)/.test(runAll)
  && /if\s*\(polishRule\)\s*parts\.push/.test(runAll), '消痕规则置于 prompt 最高优先级');

/* 6. 多模型分工：按环节取配置 */
ok(/getStepCfg\(st\.key\)/.test(runAll), '每步按环节 key 取独立模型配置');
const getStepCfg = sliceFn('getStepCfg');
ok(/DB\.get\('routeCfg'/.test(getStepCfg) && /DB\.get\('apiCfg'/.test(getStepCfg),
  '环节配置与默认配置分离（多独立模型）');
ok(/if\s*\(!rc\.enabled\)\s*return\s*def/.test(getStepCfg),
  '未启用分工时回退默认配置');

/* 7. 无 Key 降级兜底不崩溃 */
ok(/请先在「模型管理」配置 API/.test(src), '无 Key 时给出明确 UI 提示（非静默失败）');
const callLLM = sliceFn('callLLM');
ok(/if\s*\(!r\.ok\s*&&\s*r\.error\)/.test(callLLM), '调用失败统一翻转 error 文案（不抛异常）');
const humanizeErr = sliceFn('humanizeErr');
ok(/HTTP 501|返回非 JSON/.test(humanizeErr), '501/非 JSON 错误有专门人话诊断');

/* 8. 生成前连通性探测（P2 可观测） */
ok(/preRunModelCheck/.test(src), '生成前做模型连通性探测');
ok(/preRunModelCheck\(\)\.catch/.test(src), '探测挂到创作流入口且不阻塞');

/* 9. 创作流入口在灵感页可见（修复：按钮不再被 data-tab=draft 限制） */
const htmlPath = path.join(path.dirname(appPath), 'index.html');
const html = fs.existsSync(htmlPath) ? fs.readFileSync(htmlPath, 'utf8') : '';
const runBtnM = html.match(/<button[^>]*id="btnRunAll"[^>]*>/);
ok(!!runBtnM, '找到一键跑完按钮');
ok(runBtnM && !/data-tab="draft"/.test(runBtnM[0]),
  '一键跑完按钮不限制在正文 tab（灵感页也能看到下一步）');
ok(/直接点下方「🚀一键跑完」/.test(src), '灵感页占位文案直接指向下方按钮');

console.log('\n结果：' + pass + ' 通过 / ' + fail + ' 失败');
process.exit(fail ? 1 : 0);
