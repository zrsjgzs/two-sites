/* 全功能AI创作工作台 · 本地服务（静态托管 + LLM 代理）
 * 用法：node server.js  默认 0.0.0.0:8899
 * - 静态文件：index.html / app.js / data.js / style.css / vendor/* ...
 * - POST /api/proxy：{endpoint, apiKey, model, messages} -> {ok, content|error}
 *   服务端转发，绕开浏览器跨域；密钥只在请求体内透传，不落盘、不记日志。
 */
const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const ROOT = __dirname;
const PORT = Number(process.env.PORT || 8899);
const HOST = process.env.HOST || '0.0.0.0';
const TIMEOUT = Number(process.env.PROXY_TIMEOUT || 300000);
const SYNC_DIR = path.join(ROOT, '.sync-data'); // 云同步数据目录（持久卷）

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.webmanifest': 'application/manifest+json',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
  '.gif': 'image/gif', '.svg': 'image/svg+xml', '.ico': 'image/x-icon',
  '.woff': 'font/woff', '.woff2': 'font/woff2', '.ttf': 'font/ttf',
  '.map': 'application/json; charset=utf-8', '.txt': 'text/plain; charset=utf-8',
  '.zip': 'application/zip', '.md': 'text/markdown; charset=utf-8'
};

function sendJSON(res, obj, status) {
  const body = JSON.stringify(obj);
  res.writeHead(status || 200, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    'Content-Length': Buffer.byteLength(body)
  });
  res.end(body);
}

function readBody(req, limit) {
  return new Promise((resolve, reject) => {
    let data = '';
    req.on('data', c => {
      data += c;
      if (data.length > (limit || 4e6)) { reject(new Error('请求体过大')); req.destroy(); }
    });
    req.on('end', () => resolve(data));
    req.on('error', reject);
  });
}

/* 从上游返回中抽取文本，兼容 OpenAI / Ollama / 常见自建格式 */
function extractContent(j) {
  if (j == null) return null;
  if (typeof j === 'string') return j;
  if (j.choices && j.choices[0]) {
    const m = j.choices[0].message || j.choices[0].delta;
    if (m && m.content != null) return m.content;
    if (j.choices[0].text != null) return j.choices[0].text;
  }
  if (j.message && j.message.content != null) return j.message.content;
  if (j.response != null) return j.response;
  if (j.content != null) return j.content;
  return null;
}

/* 流式代理：逐块转发上游 SSE，保持连接活跃，根治网关空闲超时(504)。
 * 输出约定（SSE）：先原样转发上游 data 块；结束时补一条
 *   data: {"x-studio-done":true,"content":"<完整正文>"}
 * 前端若只想要最终正文，读这条即可；若要打字机效果，消费前面的 delta。 */
async function handleProxyStream(res, { target, headers, model, messages, ctl, timer }) {
  res.writeHead(200, {
    'Content-Type': 'text/event-stream; charset=utf-8',
    'Cache-Control': 'no-cache, no-transform',
    'Connection': 'keep-alive',
    'X-Accel-Buffering': 'no'
  });
  // 心跳：每 10s 发一个注释行，确保网关/代理不会因空闲掐断
  const beat = setInterval(() => { try { res.write(': ping\n\n'); } catch (_) {} }, 10000);
  // 断连即停：浏览器刷新/关页/切走时立刻 abort 上游 + 清心跳定时器，
  // 杜绝「前端已走、服务端还在傻跑」的僵尸连接堆积拖垮进程。
  let settled = false;
  const onClientGone = () => {
    if (settled) return;
    try { ctl.abort(); } catch (_) {}
  };
  // 用 res 而非 req：handleProxyStream 签名里没有 req，误用会在 writeHead 后抛
  // ReferenceError，导致首个字节永远发不出 → 网关 504。res 断连同样 emit close。
  res.on('close', onClientGone);
  let full = '';
  let failed = '';
  try {
    // 立刻吐一帧占位字节：平台网关对「首个响应字节」有空闲计时，上游出字前若不喂字节会被 504 掐断。
    // 高思考模型（agnes-3.0-flash 等）首字慢，这一帧 + 更密心跳把网关空闲计时打满。
    try { res.write(': start\n\n'); } catch (_) {}
    const r = await fetch(target, {
      method: 'POST',
      headers: Object.assign({}, headers, { 'Content-Type': 'application/json' }),
      body: JSON.stringify({ model: model || 'default', messages: messages || [], stream: true }),
      signal: ctl.signal
    });
    if (!r.ok || !r.body) {
      const text = r.body ? await r.text() : '';
      let err = text.slice(0, 300) || ('上游 HTTP ' + r.status);
      try { const j = JSON.parse(text); err = (j && (j.error?.message || j.error || j.message)) || err; } catch (_) {}
      failed = String(err);
    } else {
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = '';
      const flush = () => {
        let i;
        while ((i = buf.indexOf('\n')) >= 0) {
          const line = buf.slice(0, i).replace(/\r$/, '');
          buf = buf.slice(i + 1);
          if (!line.startsWith('data:')) continue;
          const data = line.slice(5).trim();
          if (!data || data === '[DONE]') continue;
          let j;
          try { j = JSON.parse(data); } catch (_) { continue; }
          const piece = extractContent(j);
          if (piece) full += piece;
          // 上游鉴权/配额错误也可能藏在流里
          if (j.error) failed = String(j.error?.message || j.error || j.error?.message || j.error);
          try { res.write('data: ' + data + '\n\n'); } catch (_) {}
        }
      };
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        flush();
      }
      buf += dec.decode();
      flush();
    }
  } catch (e) {
    failed = e.name === 'AbortError' ? ('上游超时（>' + TIMEOUT / 1000 + 's）') : (e.message || String(e));
  } finally {
    settled = true;
    clearInterval(beat);
    clearTimeout(timer);
    res.removeListener('close', onClientGone);
  }
  // 收尾：携带完整正文/错误的一条事件，前端据此一次性取结果
  try {
    const end = failed
      ? { 'x-studio-error': failed }
      : { 'x-studio-done': true, content: full };
    res.write('data: ' + JSON.stringify(end) + '\n\n');
  } catch (_) {}
  try { res.end(); } catch (_) {}
}

async function handleProxy(req, res) {
  let payload;
  try {
    payload = JSON.parse(await readBody(req));
  } catch (e) {
    return sendJSON(res, { ok: false, error: '代理请求体解析失败：' + e.message }, 400);
  }
  const { endpoint, apiKey, model, messages, stream } = payload || {};
  if (!endpoint || typeof endpoint !== 'string') {
    return sendJSON(res, { ok: false, error: '缺少 endpoint' }, 400);
  }
  // 只允许 http/https，防止 file:// 等协议被服务端访问
  if (!/^https?:\/\//i.test(endpoint)) {
    return sendJSON(res, { ok: false, error: 'endpoint 仅支持 http/https' }, 400);
  }
  // 补全 OpenAI 兼容路径：用户填 base（如 .../v4）也能用，已填全路径则不重复
  const target = /\/chat\/completions\/?$/i.test(endpoint) ? endpoint : endpoint.replace(/\/+$/, '') + '/chat/completions';

  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), TIMEOUT);
  if (timer.unref) timer.unref();
  const headers = { 'Content-Type': 'application/json' };
  if (apiKey) headers['Authorization'] = 'Bearer ' + apiKey;

  // 流式模式：把上游 SSE 逐块转发给浏览器，保持连接持续有数据，
  // 避免平台网关因「长时间无响应」判定空闲超时（504 Gateway Time-out）。
  // 同时在流里回传一个最终 result 事件携带完整正文，前端旧逻辑/新逻辑都兼容。
  if (stream === true) {
    return handleProxyStream(res, { target, headers, model, messages, ctl, timer });
  }

  try {
    const payloadOut = { model: model || 'default', messages: messages || [], stream: false };
    const r = await fetch(target, {
      method: 'POST', headers, body: JSON.stringify(payloadOut), signal: ctl.signal
    });
    const text = await r.text();
    let j;
    try { j = JSON.parse(text); } catch (_) {
      if (!r.ok) return sendJSON(res, { ok: false, error: '上游 HTTP ' + r.status + '：' + text.slice(0, 300) });
      return sendJSON(res, { ok: true, content: text }); // 上游直接返回纯文本
    }
    const content = extractContent(j);
    if (r.ok && content != null) {
      return sendJSON(res, { ok: true, content: String(content) });
    }
    const err = (j && (j.error?.message || j.error || j.message)) || ('上游 HTTP ' + r.status);
    return sendJSON(res, { ok: false, error: String(err) });
  } catch (e) {
    const msg = e.name === 'AbortError' ? ('上游超时（>' + TIMEOUT / 1000 + 's）') : (e.message || String(e));
    return sendJSON(res, { ok: false, error: msg });
  } finally {
    clearTimeout(timer);
  }
}

/* 云同步：按同步码隔离，rev 乐观锁防止多设备静默覆盖 */
function codeToFile(code) {
  const h = crypto.createHash('sha256').update(String(code)).digest('hex');
  return path.join(SYNC_DIR, h + '.json');
}
function readSyncFile(code) {
  try {
    const raw = JSON.parse(fs.readFileSync(codeToFile(code), 'utf8'));
    return { ok: true, rev: Number(raw.rev) || 0, updatedAt: raw.updatedAt || '', data: raw.data || {} };
  } catch (e) {
    if (e.code === 'ENOENT') return { ok: true, rev: 0, updatedAt: '', data: {} };
    return { ok: false, error: '读取云端数据失败：' + e.message };
  }
}
async function handleSync(req, res, u) {
  const code = (u.searchParams.get('code') || '').trim();
  if (!code) return sendJSON(res, { ok: false, error: '缺少同步码' }, 400);

  if (req.method === 'GET') {
    const r = readSyncFile(code);
    if (!r.ok) return sendJSON(res, { ok: false, error: r.error }, 500);
    return sendJSON(res, { ok: true, rev: r.rev, updatedAt: r.updatedAt, data: r.data });
  }
  if (req.method === 'POST') {
    let payload;
    try { payload = JSON.parse(await readBody(req, 2e7)); }
    catch (e) { return sendJSON(res, { ok: false, error: '同步请求体解析失败：' + e.message }, 400); }
    const { data, baseRev, force } = payload || {};
    if (!data || typeof data !== 'object') return sendJSON(res, { ok: false, error: '缺少 data' }, 400);
    const cur = readSyncFile(code);
    if (!cur.ok) return sendJSON(res, { ok: false, error: cur.error }, 500);
    // 乐观锁：本地基准版落后于云端 → 拒绝覆盖，让前端弹窗让用户选（绝不静默覆盖）
    if (!force && Number(baseRev || 0) < cur.rev) {
      return sendJSON(res, {
        ok: false, conflict: true, cloudRev: cur.rev, cloudUpdatedAt: cur.updatedAt,
        error: '云端有更新的数据（其它设备上传过）'
      });
    }
    const newRev = cur.rev + 1;
    const out = { rev: newRev, updatedAt: new Date().toISOString(), data };
    try {
      if (!fs.existsSync(SYNC_DIR)) fs.mkdirSync(SYNC_DIR, { recursive: true });
      const f = codeToFile(code), tmp = f + '.tmp';
      fs.writeFileSync(tmp, JSON.stringify(out));
      fs.renameSync(tmp, f); // 原子替换，避免写一半被读到
      return sendJSON(res, { ok: true, rev: newRev, updatedAt: out.updatedAt });
    } catch (e) {
      return sendJSON(res, { ok: false, error: '写入云端失败：' + e.message }, 500);
    }
  }
  return sendJSON(res, { ok: false, error: '同步仅支持 GET/POST' }, 405);
}

/* ================= 微信公众号草稿代理 =================
 * 只做转发，不落盘、不记日志：AppID/AppSecret 随请求体传入，用完即弃。
 * access_token 按 appid 缓存在内存（提前 5 分钟过期），失效自动刷新重试一次。
 * - POST /api/wechat/token   {appid, secret, force?}        连通测试（不回传完整 token）
 * - POST /api/wechat/upload  {appid, secret, image, ...}    上传封面图到永久素材库，返回 media_id
 * - POST /api/wechat/draft   {appid, secret, article}       新增图文草稿
 */
const WX_TOKEN_CACHE = new Map();
function wxErrText(code, msg) {
  const m = {
    40001: 'AppID 或 AppSecret 不对（或密钥被重置过）',
    40013: 'AppID 格式不对',
    40164: '调用方 IP 不在公众号白名单',
    40007: '封面 media_id 无效，请确认图片已上传到公众号素材库',
    40009: '封面图片尺寸或格式不合要求',
    40113: '图片格式微信不支持（常见于 WebP，或文件内容和扩展名不一致），请另存为标准 PNG/JPG',
    45009: '接口调用超过当天额度',
    48001: '接口未授权：公众号可能未认证，或没有该接口权限',
    50001: '接口暂时不可用，请稍后再试'
  };
  const prefix = m[code] ? m[code] + '；' : '';
  // 微信在 40164 的 errmsg 里会带上实际出口 IP，原样透传，用户可直接复制去加白名单
  return prefix + '微信返回：' + (code != null ? '[' + code + '] ' : '') + (msg || '未知错误');
}
async function wxFetchJSON(url, options) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 20000);
  if (timer.unref) timer.unref();
  try {
    const r = await fetch(url, Object.assign({}, options, { signal: ctl.signal }));
    const text = await r.text();
    try { return { ok: true, json: JSON.parse(text) }; }
    catch (_) { return { ok: false, error: '微信接口返回非 JSON：' + text.slice(0, 200) }; }
  } catch (e) {
    return { ok: false, error: e.name === 'AbortError' ? '连接微信接口超时' : (e.message || String(e)) };
  } finally { clearTimeout(timer); }
}
async function wxGetToken(appid, secret, force) {
  const now = Date.now();
  const hit = WX_TOKEN_CACHE.get(appid);
  if (!force && hit && hit.expire > now) return { ok: true, token: hit.token };
  const url = 'https://api.weixin.qq.com/cgi-bin/token?grant_type=client_credential&appid='
    + encodeURIComponent(appid) + '&secret=' + encodeURIComponent(secret);
  const r = await wxFetchJSON(url);
  if (!r.ok) return r;
  const j = r.json;
  if (j.access_token) {
    const secs = Math.max(60, (Number(j.expires_in) || 7200) - 300);
    WX_TOKEN_CACHE.set(appid, { token: j.access_token, expire: now + secs * 1000 });
    return { ok: true, token: j.access_token };
  }
  return { ok: false, error: wxErrText(j.errcode, j.errmsg) };
}
/* 纯文本正文 → 公众号可粘贴的 HTML：先转义防注入，再按行包 <p> */
function wxTextToHtml(text) {
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  return String(text || '').split(/\r?\n/).map(line => {
    const t = line.trim();
    return t ? '<p style="margin:0 0 1em;line-height:1.75;">' + esc(t) + '</p>' : '';
  }).join('') || '<p>（正文为空）</p>';
}
async function handleWechat(req, res, u) {
  let p;
  try { p = JSON.parse(await readBody(req, 8e6)); }
  catch (e) { return sendJSON(res, { ok: false, error: '请求体解析失败：' + e.message }, 400); }
  const appid = String((p && p.appid) || '').trim();
  const secret = String((p && p.secret) || '').trim();
  if (!appid || !secret) return sendJSON(res, { ok: false, error: '请先在系统设置填好 AppID 和 AppSecret' }, 400);

  if (u.pathname === '/api/wechat/token') {
    const r = await wxGetToken(appid, secret, !!p.force);
    return r.ok
      ? sendJSON(res, { ok: true, message: '连接正常，已取得 access_token（不回传密钥）' })
      : sendJSON(res, { ok: false, error: r.error });
  }

  // /api/wechat/upload —— 上传封面图到公众号永久素材库，拿 media_id
  if (u.pathname === '/api/wechat/upload') {
    const imgB64 = String((p && p.image) || '');
    const clientName = String((p && p.filename) || 'cover.jpg');
    if (!imgB64) return sendJSON(res, { ok: false, error: '请先选择一张封面图片' }, 400);
    // 兼容带 data:image/...;base64, 前缀的完整 dataURL
    const comma = imgB64.indexOf(',');
    const pure = comma >= 0 ? imgB64.slice(comma + 1) : imgB64;
    let buf;
    try { buf = Buffer.from(pure, 'base64'); }
    catch (e) { return sendJSON(res, { ok: false, error: '图片数据解析失败' }, 400); }
    if (!buf.length) return sendJSON(res, { ok: false, error: '图片数据为空' }, 400);
    if (buf.length > 5 * 1024 * 1024) return sendJSON(res, { ok: false, error: '图片超过 5MB，请换一张小一点的' }, 400);

    // 微信按文件内容验格式，不认浏览器报的 MIME；这里按文件头识别并按真实格式重写文件名/Content-Type。
    const isPng = buf.length >= 8 && buf[0] === 0x89 && buf[1] === 0x50 && buf[2] === 0x4E && buf[3] === 0x47
      && buf[4] === 0x0D && buf[5] === 0x0A && buf[6] === 0x1A && buf[7] === 0x0A;
    const isJpeg = buf.length >= 3 && buf[0] === 0xFF && buf[1] === 0xD8 && buf[2] === 0xFF;
    const isWebp = buf.length >= 12 && buf.toString('ascii', 0, 4) === 'RIFF' && buf.toString('ascii', 8, 12) === 'WEBP';
    if (isWebp) return sendJSON(res, { ok: false, error: '微信不支持 WebP 格式，请用画图/截图工具另存为标准 PNG 或 JPG 再上传' }, 400);
    if (!isPng && !isJpeg) return sendJSON(res, { ok: false, error: '图片实际内容不是标准 PNG/JPG（微信只收这两种），请另存后再上传' }, 400);
    const ext = isPng ? 'png' : 'jpg';
    const mime = isPng ? 'image/png' : 'image/jpeg';
    const stem = clientName.replace(/\.[^.\\/]+$/, '').replace(/[^\w\-]/g, '_').slice(0, 60) || 'cover';
    const filename = stem + '.' + ext;

    const boundary = '----wbwx' + Date.now().toString(36) + Math.random().toString(36).slice(2);
    const head = Buffer.from(
      '--' + boundary + '\r\n' +
      'Content-Disposition: form-data; name="media"; filename="' + filename + '"\r\n' +
      'Content-Type: ' + mime + '\r\n\r\n', 'utf8');
    const tail = Buffer.from('\r\n--' + boundary + '--\r\n', 'utf8');
    const body = Buffer.concat([head, buf, tail]);

    const tokenR = await wxGetToken(appid, secret, false);
    if (!tokenR.ok) return sendJSON(res, { ok: false, error: tokenR.error });
    const doUpload = token => wxFetchJSON(
      'https://api.weixin.qq.com/cgi-bin/material/add_material?access_token=' + encodeURIComponent(token) + '&type=image',
      { method: 'POST', headers: { 'Content-Type': 'multipart/form-data; boundary=' + boundary,
        'Content-Length': body.length }, body }
    );
    let r = await doUpload(tokenR.token);
    if (r.ok && (r.json.errcode === 40014 || r.json.errcode === 42001)) {
      const fresh = await wxGetToken(appid, secret, true);
      if (fresh.ok) r = await doUpload(fresh.token);
    }
    if (!r.ok) return sendJSON(res, { ok: false, error: r.error });
    const j = r.json;
    if (j.media_id) return sendJSON(res, { ok: true, media_id: j.media_id, url: j.url || '', message: '封面图已上传到公众号素材库，media_id 已自动填入' });
    return sendJSON(res, { ok: false, error: wxErrText(j.errcode, j.errmsg) });
  }

  // /api/wechat/draft
  const a = (p && p.article) || {};
  const title = String(a.title || '未命名').trim().slice(0, 64);
  const thumb = String(a.thumb_media_id || '').trim();
  if (!thumb) return sendJSON(res, { ok: false, error: '缺少封面 media_id：请先在公众号素材库上传一张图片，把 media_id 填进系统设置' }, 400);

  const tokenR = await wxGetToken(appid, secret, false);
  if (!tokenR.ok) return sendJSON(res, { ok: false, error: tokenR.error });

  const buildArticle = () => ({
    article_type: 'news',
    title,
    author: String(a.author || '').slice(0, 20),
    digest: String(a.digest || a.content || '').replace(/<[^>]*>/g, '').slice(0, 100),
    content: wxTextToHtml(a.content),
    content_source_url: String(a.content_source_url || ''),
    thumb_media_id: thumb,
    need_open_comment: a.need_open_comment ? 1 : 0,
    only_fans_can_comment: false
  });
  const postDraft = async token => wxFetchJSON(
    'https://api.weixin.qq.com/cgi-bin/draft/add?access_token=' + encodeURIComponent(token),
    { method: 'POST', headers: { 'Content-Type': 'application/json; charset=utf-8' },
      body: JSON.stringify({ articles: [buildArticle()] }) }
  );

  let r = await postDraft(tokenR.token);
  // token 失效/过期（40014/42001）→ 强制刷新后重试一次，不让用户手动再来一遍
  if (r.ok && (r.json.errcode === 40014 || r.json.errcode === 42001)) {
    const fresh = await wxGetToken(appid, secret, true);
    if (fresh.ok) r = await postDraft(fresh.token);
  }
  if (!r.ok) return sendJSON(res, { ok: false, error: r.error });
  const j = r.json;
  if (j.media_id) return sendJSON(res, { ok: true, media_id: j.media_id, message: '已存入公众号草稿箱' });
  return sendJSON(res, { ok: false, error: wxErrText(j.errcode, j.errmsg) });
}

function serveStatic(res, pathname) {
  let rel = decodeURIComponent(pathname);
  if (rel === '/' || rel === '') rel = '/index.html';
  // 禁止访问隐藏目录/文件（云端同步数据 .sync-data 等）
  if (rel.split('/').some(seg => seg.startsWith('.'))) {
    res.writeHead(404); return res.end('Not Found');
  }
  let file = path.normalize(path.join(ROOT, rel));
  // 防目录穿越：必须落在 ROOT 内
  if (file !== ROOT && !file.startsWith(ROOT + path.sep)) {
    res.writeHead(403); return res.end('Forbidden');
  }
  fs.stat(file, (err, st) => {
    if (err || st.isDirectory()) {
      // SPA 回退到 index.html
      const fallback = path.join(ROOT, 'index.html');
      return fs.readFile(fallback, (e2, buf) => {
        if (e2) { res.writeHead(404); return res.end('Not Found'); }
        res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-cache' });
        res.end(buf);
      });
    }
    const ext = path.extname(file).toLowerCase();
    res.writeHead(200, {
      'Content-Type': MIME[ext] || 'application/octet-stream',
      'Cache-Control': 'no-cache'
    });
    fs.createReadStream(file).pipe(res);
  });
}

const server = http.createServer((req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type, Authorization');
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
  if (req.method === 'OPTIONS') { res.writeHead(204); return res.end(); }

  let u;
  try { u = new URL(req.url, 'http://' + (req.headers.host || 'localhost')); }
  catch (_) { res.writeHead(400); return res.end('Bad Request'); }

  if (u.pathname === '/api/proxy' && req.method === 'POST') return handleProxy(req, res);
  if ((u.pathname === '/api/wechat/token' || u.pathname === '/api/wechat/draft' || u.pathname === '/api/wechat/upload') && req.method === 'POST') return handleWechat(req, res, u);
  if (u.pathname === '/api/health') return sendJSON(res, { ok: true, service: 'studio-proxy', port: PORT, wechat: true });
  if (u.pathname === '/api/sync') return handleSync(req, res, u);
  if (req.method === 'POST' || req.method === 'PUT') { res.writeHead(405); return res.end('Method Not Allowed'); }
  return serveStatic(res, u.pathname);
});

server.listen(PORT, HOST, () => {
  console.log('[studio] 服务已启动 http://' + HOST + ':' + PORT);
  console.log('[studio] 静态根目录：' + ROOT);
  console.log('[studio] 代理端点：POST /api/proxy  超时 ' + TIMEOUT / 1000 + 's');
  console.log('[studio] 公众号草稿：POST /api/wechat/token | /api/wechat/upload | /api/wechat/draft');
});
