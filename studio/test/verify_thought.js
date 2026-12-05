'use strict';
/* 验证思考型模型 thought 兜底：
   - callLLMRaw 在 content 为空时读 thought / reasoning_content
   - runAll 的「空 content 拦截」改成 thoughtOnly 不拦（保留内容，提示用户）
   不修改 app.js 逻辑，只构造 mock 上游响应 + 提取 callLLMRaw 函数体验证行为 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const APP_DIR = 'E:\\.workbuddy\\吉祥\\创作工作台-快照1731\\workbuddy-studio';
const appCode = fs.readFileSync(path.join(APP_DIR, 'app.js'), 'utf8');

function extractFn(name) {
  const re = new RegExp('(?:async\\s+)?function\\s+' + name + '\\b[\\s\\S]*?\\n}');
  return appCode.match(re)[0];
}

// 沙箱：覆盖 callLLMRaw 全部依赖
function makeResp(opts) {
  // opts: { ok, status, json, body, ctype } —— 模拟 fetch 返回
  const r = {
    ok: !!opts.ok, status: opts.status || 200,
    headers: { get: () => opts.ctype || 'application/json' },
    body: null,
    text: async () => JSON.stringify(opts.json || {})
  };
  if (opts.body) {
    const chunks = opts.body;
    let idx = 0;
    r.body = {
      getReader: () => ({
        read: async () => (idx < chunks.length
          ? { done: false, value: chunks[idx++] }
          : { done: true, value: undefined })
      })
    };
  }
  return r;
}

const sandbox = {
  console, String, Number, Array, Object, Math, JSON, Date, RegExp, Error,
  setTimeout, clearTimeout, Promise, TextDecoder, URL,
  fetch: async () => sandbox._nextResp
};
sandbox.window = sandbox; sandbox.globalThis = sandbox;
vm.createContext(sandbox);

// 定义 isLocalEndpoint / readJsonSafe / callLLMRaw
vm.runInContext(extractFn('isLocalEndpoint'), sandbox);
vm.runInContext(extractFn('readJsonSafe'), sandbox);
vm.runInContext(extractFn('callLLMRaw'), sandbox);

async function main() {
  let pass = 0, fail = 0;
  function check(name, cond, extra) {
    if (cond) { pass++; console.log('  ✅ ' + name + (extra ? '  ' + extra : '')); }
    else { fail++; console.log('  ❌ ' + name + (extra ? '  ' + extra : '')); }
  }

  /* [1] 本地端点：思考型模型返回 content 空 + thought 有正文 */
  console.log('\n[1] 本地端点 thought 兜底');
  const j1 = {
    choices: [{ message: { content: '', thought: '这是模型思考后得出的正文，用于验证 thought 兜底。' } }]
  };
  sandbox._nextResp = makeResp({ ok: true, json: j1 });
  const r1 = await sandbox.callLLMRaw({ base: 'http://localhost:11434/v1', model: 'deepseek-r1' }, [{ role: 'user', content: '测试' }]);
  check('content 空 + thought 有值 -> ok=true', r1.ok === true, 'ok=' + r1.ok + ' error=' + r1.error);
  check('content 取 thought 值', r1.content && r1.content.indexOf('思考后得出的正文') >= 0,
    'content=' + (r1.content ? r1.content.slice(0, 30) : '(空)'));
  check('标记 thoughtOnly=true', r1.thoughtOnly === true, 'thoughtOnly=' + r1.thoughtOnly);

  /* [2] 本地端点：content 有值时不兜底 */
  console.log('\n[2] 本地端点正常 content（不触发兜底）');
  sandbox._nextResp = makeResp({
    ok: true,
    json: {
      choices: [{ message: { content: '这是正常正文', thought: '这是思考内容' } }]
    }
  });
  const r2 = await sandbox.callLLMRaw({ base: 'http://localhost:11434/v1', model: 'qwen2.5' }, [{ role: 'user', content: '测试' }]);
  check('content 有值 -> ok=true 且取 content', r2.ok === true && r2.content === '这是正常正文',
    'content=' + r2.content + ' thoughtOnly=' + r2.thoughtOnly);
  check('thoughtOnly=false', r2.thoughtOnly === false, 'thoughtOnly=' + r2.thoughtOnly);

  /* [3] 本地端点：content 空 + thought 也空 -> 失败 */
  console.log('\n[3] 本地端点 双空（真失败）');
  sandbox._nextResp = makeResp({
    ok: true,
    json: {
      choices: [{ message: { content: '', thought: '' } }]
    }
  });
  const r3 = await sandbox.callLLMRaw({ base: 'http://localhost:11434/v1', model: 'deepseek-r1' }, [{ role: 'user', content: '测试' }]);
  check('双空 -> ok=false', r3.ok === false, 'ok=' + r3.ok + ' error=' + r3.error);

  /* [4] reasoning_content 字段兜底（Qwen3 / Kimi-thinking） */
  console.log('\n[4] 本地端点 reasoning_content 兜底');
  sandbox._nextResp = makeResp({
    ok: true,
    json: {
      choices: [{ message: { content: '', reasoning_content: '这是 Qwen3 的推理字段，用于验证 reasoning_content 兜底。' } }]
    }
  });
  const r4 = await sandbox.callLLMRaw({ base: 'http://localhost:11434/v1', model: 'qwen3' }, [{ role: 'user', content: '测试' }]);
  check('reasoning_content 兜底 -> ok=true', r4.ok === true, 'ok=' + r4.ok);
  check('content 取 reasoning_content', r4.content && r4.content.indexOf('Qwen3') >= 0,
    'content=' + (r4.content ? r4.content.slice(0, 30) : '(空)'));

  console.log('\n========== 结果：' + pass + ' 通过 / ' + fail + ' 失败 ==========');
  process.exit(fail === 0 ? 0 : 1);
}
main();
