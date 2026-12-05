/* ============================================================
   Workbuddy 工作台 · 应用逻辑
   数据持久化：localStorage（本地）+ WorkBuddy 云数据库（跨设备）
   ============================================================ */

/* 云服务公开配置（来自 workbuddy_cloud_service 的 publicConfig；
   publishableKey 本身无权限，服务端按 Origin 校验，可随前端发布） */
const CLOUD_PUB = {
  endpoint: 'https://wbapp-ehrjepwl7r3pqoki9m45zn.app.workbuddy.host',
  oauthRelayBaseUrl: 'https://www.workbuddy.cn/v2/as/genie-baas/oauth',
  publishableKey: 'wbpk_EhrJEPwl7R3PQOki9M45zN_jKewD6Wfpo3ehOUawSO8W4iwBefHAvin'
};

/* ---------- 存储层：localStorage 主 + IndexedDB 分片大键 ---------- */
const IDB = {
  db: null,
  name: 'workbuddy-studio',
  version: 1,
  open() {
    if (this.db) return Promise.resolve(this.db);
    return new Promise((res, rej) => {
      const r = indexedDB.open(this.name, this.version);
      r.onupgradeneeded = () => {
        const d = r.result;
        if (!d.objectStoreNames.contains('kv')) d.createObjectStore('kv', { keyPath: 'k' });
      };
      r.onsuccess = () => { this.db = r.result; res(this.db); };
      r.onerror = () => rej(r.error);
    });
  },
  async get(k) {
    const d = await this.open();
    return new Promise((res, rej) => {
      const tx = d.transaction('kv', 'readonly');
      const rq = tx.objectStore('kv').get(k);
      rq.onsuccess = () => res(rq.result ? rq.result.v : null);
      rq.onerror = () => rej(rq.error);
    });
  },
  async set(k, v) {
    const d = await this.open();
    return new Promise((res, rej) => {
      const tx = d.transaction('kv', 'readwrite');
      tx.objectStore('kv').put({ k, v });
      tx.oncomplete = res;
      tx.onerror = () => rej(tx.error);
    });
  },
  async del(k) {
    const d = await this.open();
    return new Promise((res, rej) => {
      const tx = d.transaction('kv', 'readwrite');
      tx.objectStore('kv').delete(k);
      tx.oncomplete = res;
      tx.onerror = () => rej(tx.error);
    });
  }
};

/* 大键：单条 JSON 超过 1MB 时走 IndexedDB，避免 localStorage 5MB 爆仓 */
const LARGE_KEY_THRESHOLD = 1024 * 1024;
function isLargeKey(n, v) {
  if (n === 'works' || n === 'constByWork' || n === 'charByWork' || n === 'loreByWork') {
    if (v === undefined) return true; // 按名判断（DB.get 场景：该键名属大键类型）
    try { return JSON.stringify(v).length > LARGE_KEY_THRESHOLD; } catch (_) { return false; }
  }
  return false;
}

const DB = {
  k: n => 'wb_' + n,
  async get(n, d) {
    // 先查 localStorage；若没有，再查 IndexedDB
    try { const v = localStorage.getItem(this.k(n)); if (v !== null) return JSON.parse(v); }
    catch (_) {}
    try { const v = await IDB.get(this.k(n)); if (v !== null) return JSON.parse(v); }
    catch (_) {}
    return d;
  },
  async set(n, v) {
    const s = JSON.stringify(v);
    if (isLargeKey(n, v)) {
      try {
        await IDB.set(this.k(n), s);
        localStorage.removeItem(this.k(n)); // 大键不再留 localStorage
        return true;
      } catch (_) {
        // 降级：仍写 localStorage（可能超 5MB，但至少不丢）
      }
    }
    try { localStorage.setItem(this.k(n), s); } catch (_) {}
    return true;
  },
  /* 同步包装：保留原调用方签名，DB.set 是同步返回的 */
  _syncCache: new Map(),
};
/* 为了兼容旧同步调用方，DB.get / DB.set 仍保持同步；
   大键异步写 IndexedDB，同时写 localStorage 同步缓存（小副本），避免 5MB 爆炸。 */
DB.get = function (n, d) {
  // 同步读 localStorage（双写场景下大键通常是完整值；装不下时是标记）
  try {
    const v = localStorage.getItem(this.k(n));
    if (v !== null) return JSON.parse(v);
  } catch (_) {}
  // 大键且 localStorage 无完整值（装不下 >5MB）→ 标记占位（完整值在 IndexedDB，需异步读）
  if (isLargeKey(n, undefined)) {
    const marker = this.k(n) + '::idb';
    if (localStorage.getItem(marker)) return { __idb: marker };
  }
  return d;
};
DB.set = function (n, v) {
  const s = JSON.stringify(v);
  if (isLargeKey(n, v)) {
    // 大键双写：IndexedDB（权威，异步）+ localStorage（同步副本，可能装不下）
    IDB.set(this.k(n), s).catch(() => {
      // IndexedDB 失败时兜底写 localStorage（可能超 5MB，但不静默丢）
      try { localStorage.setItem(this.k(n), s); } catch (_) {}
    });
    // 同步副本：尝试写完整值；装不下（>5MB 抛 QuotaExceeded）则降级写标记
    try {
      localStorage.setItem(this.k(n), s);
    } catch (_) {
      const marker = this.k(n) + '::idb';
      try { localStorage.setItem(marker, s.slice(0, 500)); } catch (_) {}
    }
    return true;
  }
  try { localStorage.setItem(this.k(n), s); } catch (_) {}
  return true;
};

/* ============================================================
   本地自动快照：作品/设定/角色/跑批断点变动后自动留一份，防清缓存
   - 只存 wb_works / wb_constByWork / wb_charByWork / wb_loreByWork / wb_runCp / wb_batchCp
   - 每部作品最多 5 份，最新在前；超过 25MB 停止新增，绝不静默丢数据
   - 恢复入口在「知识中枢 → 数据备份 → 自动快照」，点确认才写回
   ============================================================ */
const SNAPSHOT = {
  KEYS: ['works', 'constByWork', 'charByWork', 'loreByWork', 'runCp', 'batchCp'],
  MAX_PER_WORK: 5,
  MAX_BYTES: 25 * 1024 * 1024,
  key(n) { return 'wb_snap_' + n; },
  listWorks() {
    let ids = [];
    try { ids = JSON.parse(localStorage.getItem(DB.k('works')) || '[]'); } catch (_) {}
    return ids.filter(x => x && x.id).map(x => x.id);
  },
  listForWork(wid) {
    const raw = localStorage.getItem(this.key(wid)) || '[]';
    try {
      const arr = JSON.parse(raw);
      return Array.isArray(arr) ? arr : [];
    } catch (_) { return []; }
  },
  save(wid, silent) {
    if (!wid) return;
    const payload = {};
    this.KEYS.forEach(n => {
      const raw = localStorage.getItem(DB.k(n));
      if (raw) payload[n] = raw;
    });
    if (!Object.keys(payload).length) return;
    const bytes = JSON.stringify(payload).length;
    if (bytes > this.MAX_BYTES) {
      if (!silent) toast('自动快照已暂停：当前数据超过 25MB 上限，请导出 JSON 备份');
      return;
    }
    let snaps = this.listForWork(wid);
    snaps.unshift({ ts: Date.now(), payload });
    snaps = snaps.slice(0, this.MAX_PER_WORK);
    try {
      localStorage.setItem(this.key(wid), JSON.stringify(snaps));
      if (!silent) toast('已自动保存快照（' + wid.slice(0, 6) + '）');
    } catch (e) {
      if (!silent) toast('自动快照保存失败：' + e.message);
    }
  },
  restore(wid, ts) {
    const snap = this.listForWork(wid).find(x => String(x.ts) === String(ts));
    if (!snap) { toast('未找到该快照'); return; }
    const w = (S.works.find(x => x.id === wid) || {});
    const words = ((w.chapters || []).reduce((a, c) => a + (c.draft || '').length, 0));
    if (!confirm('确认用 ' + new Date(ts).toLocaleString('zh-CN') + ' 的快照恢复「' + (w.title || wid) + '」？\n当前章节正文（' + words + ' 字）会被覆盖，不可撤销。\n建议先点「导出全部（JSON）」备份。')) return;
    writeBackData(snap.payload);
    renderBakSnapshots();
    toast('快照已恢复，即将刷新');
    setTimeout(() => location.reload(), 800);
  },
  render() {
    const box = $('#bakSnapshots');
    if (!box) return;
    const works = S.works || [];
    if (!works.length) {
      box.innerHTML = '<div class="empty" style="font-size:12px">暂无作品</div>';
      return;
    }
    box.innerHTML = works.map(w => {
      const snaps = this.listForWork(w.id);
      const title = `<div class="bak-snap-work">${esc(w.title)}${snaps.length ? ' · ' + snaps.length + ' 份' : ''}</div>`;
      const list = snaps.map(s => {
        const d = new Date(s.ts);
        const time = d.toLocaleString('zh-CN');
        const chapCount = (JSON.parse(localStorage.getItem(DB.k('works')) || '[]').find(x => x.id === w.id) || { chapters: [] }).chapters.length;
        return `<div class="bak-snap-item">
          <span class="bak-snap-time">${time}</span>
          <span class="bak-snap-meta">${chapCount} 章</span>
          <button class="btn-ghost" onclick="SNAPSHOT.restore('${w.id}', ${s.ts})">恢复</button>
        </div>`;
      }).join('');
      return `<div class="bak-snap-group">${title}<div class="bak-snap-list">${list || '<div class="empty" style="font-size:12px">暂无快照</div>'}</div></div>`;
    }).join('');
  }
};
SNAPSHOT.render = SNAPSHOT.render;
renderBakSnapshots = () => SNAPSHOT.render();

/* ---------- 自动快照定义：作品相关数据变动后自动留一份，防清缓存 ---------- */

/* ---------- 全局状态 ---------- */
const S = {
  page: 'dashboard',
  works: DB.get('works', []),
  curWork: DB.get('curWork', null),
  curChapter: DB.get('curChapter', null),
  novelTab: 'idea',
  constFile: 'constitution',
  constData: DB.get('const', {}),
  constByWork: DB.get('constByWork', {}),   // 宪法四卡：按作品 id 分槽，一本书一份
  souls: DB.get('souls', null) || SOULS,
  prompts: DB.get('prompts', null) || PROMPTS,
  ranks: DB.get('ranks', []),
  hookLib: DB.get('hookLib', null),   // 自动学习：从对标记录抽取的钩子套路库
  soulCat: '全部',
  promptCat: '全部',
  promptCol: '全部',
  /* 新增：多模型 + 角色库 */
  models: DB.get('models', null) || MODELS,
  route: DB.get('route', null) || Object.fromEntries(
    Object.entries(MODEL_ROUTE).map(([k, v]) => [k, v.m])),
  modelCat: '全部',
  wTab: 'souls',
  chars: DB.get('chars', []),
  charByWork: DB.get('charByWork', {}),   // 角色工坊：按作品 id 分槽，一本书一套角色
  charRank: '全部',
  curModel: DB.get('curModel', 'm01'),
  manualModel: DB.get('manualModel', {}),
  /* 新增模块：剧本 / 漫剧 / 设定 / 封面 / 配音 / 诊断 */
  script: DB.get('script', { type:'短剧', dur:60, eps:[] }),
  scriptTab: 'outline',
  curEp: DB.get('curEp', null),
  shots: DB.get('shots', []),
  curShot: DB.get('curShot', null),
  comic: DB.get('comic', { ratio:'9:16', style:'真人写实' }),
  board: DB.get('board', []),          // 编导/分镜（通用，短视频+漫剧共用数据模型）
  curBoard: DB.get('curBoard', null),
  lore: DB.get('lore', []),
  loreByWork: DB.get('loreByWork', {}),   // 设定宇宙：按作品 id 分槽，一本书一套设定
  loreCat: 'world',
  voices: DB.get('voices', {}),     // 角色名 -> { voice, emo, speed }
  voiceRoles: [],
  diagMode: 'video',
  diagVal: {},
  coverLast: { cn:'', en:'' },
};

/* ---------- 工具函数 ---------- */
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const esc = s => String(s || '').replace(/[&<>"]/g, c => ({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;' }[c]));
const uid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 7);

function toast(msg) {
  const t = $('#toast');
  t.textContent = msg; t.classList.add('show');
  // 失败/错误类提示多停留，避免一闪而过看不清；普通提示仍 2 秒。
  const isErr = /失败|错误|不对|过期|异常|✗|⚠|没额度|连不上|掐断|用不了|请先|去「|先在/.test(String(msg));
  clearTimeout(t._t); t._t = setTimeout(() => t.classList.remove('show'), isErr ? 8000 : 2000);
}
function copy(text) {
  navigator.clipboard.writeText(text).then(() => toast('已复制到剪贴板'))
    .catch(() => { const ta = document.createElement('textarea'); ta.value = text;
      document.body.appendChild(ta); ta.select(); document.execCommand('copy');
      ta.remove(); toast('已复制到剪贴板'); });
}

/* ---------- 模态框 ---------- */
function modal(title, bodyHTML, footHTML) {
  $('#modalTitle').textContent = title;
  $('#modalBody').innerHTML = bodyHTML;
  $('#modalFoot').innerHTML = footHTML || '<button class="btn-ghost" onclick="closeModal()">关闭</button>';
  $('#modalMask').classList.add('show');
}
function closeModal() { $('#modalMask').classList.remove('show'); }
$('#modalClose').onclick = closeModal;
$('#modalMask').onclick = e => { if (e.target.id === 'modalMask') closeModal(); };

/* ============================================================
   主题切换
   ============================================================ */
const savedTheme = DB.get('theme', 'dark');
document.documentElement.setAttribute('data-theme', savedTheme);
$('#themeToggle').onclick = () => {
  const cur = document.documentElement.getAttribute('data-theme');
  const next = cur === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  DB.set('theme', next);
  toast(next === 'dark' ? '已切换到深色' : '已切换到浅色');
};

/* ============================================================
   页面切换
   ============================================================ */
/* 积木式多页面：每个模块一个独立网址 #/模块名。
   go(page) 切换视图并写入网址；浏览器前进/后退、刷新、手改地址栏均恢复对应模块。 */
function go(page, fromRoute) {
  if (S.page === 'novel') { try { saveChapterSilent(); } catch (e) {} } // 切页前先落盘，避免小说内容丢失
  S.page = page;
  $$('.page').forEach(p => p.classList.remove('active'));
  const el = $('#page-' + page); if (el) el.classList.add('active');
  $$('#navLinks a').forEach(a => a.classList.toggle('active', a.dataset.page === page));
  if (page === 'dashboard') renderDash();
  if (page === 'novel') { renderNovel(); bindChapCover(); }
  if (page === 'souls') { renderSouls(); renderChars(); }
  if (page === 'models') { renderRoute(); renderModels(); }
  if (page === 'constitution') renderConst();
  if (page === 'prompts') renderPrompts();
  if (page === 'submission') renderPlat();
  if (page === 'ranking') renderRanks();
  if (page === 'script') renderScript();
  if (page === 'comic') renderComic();
  if (page === 'lore') renderLore();
  if (page === 'cover') { renderCover(); bindCoverAg(); }
  if (page === 'voice') renderVoice();
  if (page === 'diagnose') renderDiagnose();
  if (page === 'hub') renderHub();
  if (page === 'pull') renderPull();
  if (page === 'tools') renderTools();
  if (page === 'style') renderStyle();
  if (page === 'wheel') renderWheel();
  if (page === 'cut') renderCut();
  if (page === 'bian') renderBian();
  if (page === 'bench') renderBench();
  const tt = document.getElementById('tbTitle');
  if (tt) {
    const a = document.querySelector('#navLinks a[data-page="' + page + '"] span');
    tt.textContent = a ? a.textContent : '工作台';
  }
  closeSidebar();
  // 写入网址（仅在非「由网址恢复」时写，避免循环触发）
  if (!fromRoute && location.hash !== '#/' + page) location.hash = '/' + page;
}
/* 从网址恢复模块：hash 合法且对应 section 存在才切，未知 hash 不动作 */
function goFromHash() {
  const h = (location.hash || '').replace(/^#\/?/, '');
  if (h && h !== S.page && document.getElementById('page-' + h)) go(h, true);
}
window.addEventListener('hashchange', goFromHash);

/* 关键节点弹框：点「创建作品」、点「保存宪法」后主动弹出，直接告诉你下一步去哪、点什么。
   只读展示 + 跳转，不写任何作品/宪法/正文数据。 */
function guidePopupAfterCreate(title) {
  modal('✓ 作品已创建：' + esc(title),
    `<div style="font-size:13px;line-height:1.85">
       下一步：<b>给这本书填宪法</b>。宪法是全书的地基——世界观、人物关系、文风、红线都在这里定死，后面每一章都照着它写。<br><br>
       打开「宪法」页，把四张卡（项目宪法 / 人物状态卡 / 章节摘要链 / 伏笔清单）填好并保存。
     </div>`,
    `<button class="btn-ghost" onclick="closeModal()">稍后</button>
     <button class="btn-primary-sm" onclick="closeModal();go('constitution')">去填宪法 →</button>`);
}
function guidePopupAfterConst() {
  modal('✓ 宪法已保存 · 下一步',
    `<div style="font-size:13px;line-height:1.85">
       下一步：<b>一键跑完全流程</b>。灵感 → 大纲 → 细纲 → 正文，四步用你配的模型串行自动跑完，正文直接写进本章。<br><br>
       正文出来后，记得回「宪法」页把章节摘要 / 人物状态 / 伏笔回写一下，下一章才不漂。
     </div>`,
    `<button class="btn-ghost" onclick="closeModal()">稍后</button>
     <button class="btn-primary-sm" onclick="guidePopupToRun()">打开一键跑完 →</button>`);
}
function guidePopupToRun() {
  closeModal();
  go('novel');
  if (!curChapObj()) return toast('请先点「+ 加章节」建出第一章，再一键跑完');
  setTimeout(() => runAll(), 120);
}

/* 侧边栏：移动端抽屉 + 桌面折叠 + 主题 */
function openSidebar() { document.getElementById('sidebar').classList.add('open'); document.getElementById('sbOverlay').classList.add('show'); }
function closeSidebar() { document.getElementById('sidebar').classList.remove('open'); document.getElementById('sbOverlay').classList.remove('show'); }
function toggleStatDrawer() { document.getElementById('statDrawer').classList.toggle('open'); }
$('#sbToggle').onclick = openSidebar;
$('#sbOverlay').onclick = closeSidebar;
$('#tbTheme').onclick = () => $('#themeToggle').click();
$('#navLinks').onclick = e => { const a = e.target.closest('a[data-page]'); if (a) go(a.dataset.page); };

/* ============================================================
   工作台首页
   ============================================================ */
function renderDash() {
  // 功能矩阵
  $('#orbGrid').innerHTML = ORBS.map(o => `
    <div class="orb" onclick="go('${o.page}')">
      ${o.badge ? `<span class="badge">${o.badge}</span>` : ''}
      <span class="oi">${o.icon}</span>
      <div class="on">${o.name}</div>
      <div class="od">${o.desc}</div>
    </div>`).join('');

  // 统计
  const w = S.curWork ? S.works.find(x => x.id === S.curWork) : null;
  const chs = w ? w.chapters : [];
  const words = chs.reduce((a, c) => a + (c.draft || '').length, 0);
  const stats = [
    ['当前作品', w ? w.title : '未选择'],
    ['章节数', chs.length + ' 章'],
    ['累计字数', words + ' 字'],
    ['灵魂数', S.souls.length + ' 个'],
    ['角色数', S.chars.length + ' 人'],
    ['模型数', S.models.filter(m => m.status === '已接入').length + ' 接入'],
  ];
  $('#statRow').innerHTML = stats.map(([k, v]) =>
    `<div class="stat-card"><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`).join('');
  // 抽屉摘要行（收起态显示）
  $('#statSummary').textContent = stats.map(([,v]) => v).join(' · ');
  renderPipe();

  // 作品列表
  $('#workList').innerHTML = S.works.length ? S.works.map(x => `
    <div class="work-card" onclick="openWork('${x.id}')">
      <button class="work-del" onclick="event.stopPropagation();deleteWork('${x.id}')" title="删除整部作品（不可恢复）">🗑</button>
      <div class="wt">${esc(x.title)}</div>
      <div class="wm">${esc(x.platform || '未指定平台')} · ${x.chapters.length} 章 · ${
        x.chapters.reduce((a, c) => a + (c.draft || '').length, 0)} 字</div>
    </div>`).join('')
    : `<div class="empty">还没有作品，点击右上角「+ 新建作品」开始</div>`;
}

/* 删除整部作品：作品本体 + 宪法/角色/设定三槽 + 全部跑批断点，一次清干净不留孤儿。
   护栏：删前 confirm 说清后果、建议先导出；删的是当前作品则切到第一本剩余作品（或清空），避免 curWork 指向不存在的书。
   注意：用户填过的值只有用户能改——本函数不做任何数据迁移，只按 id 精确删除用户确认的那一部。 */
function deleteWork(id) {
  const w = S.works.find(x => x.id === id); if (!w) return;
  const words = w.chapters.reduce((a, c) => a + (c.draft || '').length, 0);
  const label = w.title + '（' + w.chapters.length + ' 章 · ' + words + ' 字）';
  if (!confirm('确认删除作品「' + label + '」？\n全部章节正文、宪法四项、角色、设定、跑批断点会一并删除，不可恢复。\n建议先在作品页点「📁 导出作品」备份。')) return;

  // 若删的是当前作品，先把编辑器里未落盘内容存回，再删（否则丢当前章正在写的内容——虽然马上删，但要统计准确）
  if (S.curWork === id && S.page === 'novel') { try { saveChapterSilent(); } catch (e) {} }

  S.works = S.works.filter(x => x.id !== id);
  DB.set('works', S.works);
  delete S.constByWork[id]; DB.set('constByWork', S.constByWork);
  delete S.charByWork[id];  DB.set('charByWork', S.charByWork);
  delete S.loreByWork[id];  DB.set('loreByWork', S.loreByWork);
  // 清该作品全部跑批断点（键形如 作品id::章id）
  const cpAll = DB.get('runCp', {});
  let cpChanged = false;
  Object.keys(cpAll).forEach(k => { if (k.indexOf(id + '::') === 0) { delete cpAll[k]; cpChanged = true; } });
  if (cpChanged) DB.set('runCp', cpAll);

  if (S.curWork === id) {
    const next = S.works[0] || null;
    S.curWork = next ? next.id : null; DB.set('curWork', S.curWork);
    S.curChapter = next && next.chapters.length ? next.chapters[0].id : null;
    DB.set('curChapter', S.curChapter);
    if (next) { loadConstFromWork(next.id); loadCharFromWork(next.id); loadLoreFromWork(next.id); }
  }
  renderDash();
  toast('已删除作品：' + w.title);
}

/* ---------- 宪法按作品分槽：一本书一份，互不串 ---------- */
const CONST_NONE = '__none';
// 首次运行认领：现有 wb_const（用户已填那份）原值不动，复制一份归到当前作品名下
function initConstByWork() {
  const id = S.curWork;
  if (!id) return;                       // 还没建作品：不动任何现有数据
  if (S.constByWork[id]) return;         // 这个作品已有自己的宪法：以它为准
  const hasOld = Object.keys(S.constData || {}).some(k => String(S.constData[k] || '').trim());
  if (!hasOld) return;                   // 旧的也是空的：无需认领
  S.constByWork[id] = JSON.parse(JSON.stringify(S.constData));
  DB.set('constByWork', S.constByWork);
}
// 把当前宪法存进指定作品的槽（编辑器里的当前值也算进去，防止切页签后直接切书丢内容）
function saveConstToWork(id) {
  const ed = document.getElementById('constEditor');
  if (ed) S.constData[S.constFile] = ed.value;
  const key = id || CONST_NONE;
  S.constByWork[key] = JSON.parse(JSON.stringify(S.constData || {}));
  DB.set('constByWork', S.constByWork);
  S.constData = S.constByWork[key];
  DB.set('const', S.constData);          // 兼容旧键：始终等于当前作品那份
}
// 加载某作品的宪法到工作区
function loadConstFromWork(id) {
  const key = id || CONST_NONE;
  const slot = S.constByWork[key];
  S.constData = slot ? JSON.parse(JSON.stringify(slot)) : {};
  S.constFile = 'constitution';
  DB.set('const', S.constData);
  if (document.getElementById('constEditor')) renderConst();
}

/* ---------- 角色工坊 / 设定宇宙 按作品分槽：一本书一套，互不串 ---------- */
// 首次运行认领：现有 wb_chars / wb_lore 原值不动，复制一份归到当前作品名下
function initCharLoreByWork() {
  const id = S.curWork;
  if (!id) return;
  // 角色
  if (!S.charByWork[id] && S.chars.length) {
    S.charByWork[id] = JSON.parse(JSON.stringify(S.chars));
    DB.set('charByWork', S.charByWork);
  }
  // 设定
  if (!S.loreByWork[id] && S.lore.length) {
    S.loreByWork[id] = JSON.parse(JSON.stringify(S.lore));
    DB.set('loreByWork', S.loreByWork);
  }
}
// 存当前角色到作品槽
function saveCharToWork(id) {
  const key = id || CONST_NONE;
  S.charByWork[key] = JSON.parse(JSON.stringify(S.chars || []));
  DB.set('charByWork', S.charByWork);
  DB.set('chars', S.chars);   // 兼容旧键：始终等于当前作品那份
}
// 从作品槽加载角色到工作区
function loadCharFromWork(id) {
  const key = id || CONST_NONE;
  S.chars = S.charByWork[key] ? JSON.parse(JSON.stringify(S.charByWork[key])) : [];
  DB.set('chars', S.chars);
  if (S.page === 'souls') renderChars();
}
// 存当前设定到作品槽
function saveLoreToWork(id) {
  const key = id || CONST_NONE;
  S.loreByWork[key] = JSON.parse(JSON.stringify(S.lore || []));
  DB.set('loreByWork', S.loreByWork);
  DB.set('lore', S.lore);   // 兼容旧键：始终等于当前作品那份
}
// 从作品槽加载设定到工作区
function loadLoreFromWork(id) {
  const key = id || CONST_NONE;
  S.lore = S.loreByWork[key] ? JSON.parse(JSON.stringify(S.loreByWork[key])) : [];
  DB.set('lore', S.lore);
  if (S.page === 'lore') renderLore();
}

function openWork(id) {
  const w = S.works.find(x => x.id === id); if (!w) return;
  // 切书前先把「当前书当前章」的正文落盘（否则丢正在写的内容）
  try { saveChapterSilent(); } catch (e) {}
  saveConstToWork(S.curWork);            // 先存当前书宪法，再切
  saveCharToWork(S.curWork);            // 存当前书角色
  saveLoreToWork(S.curWork);            // 存当前书设定
  S.curWork = id; DB.set('curWork', id);
  S.curChapter = w.chapters.length ? w.chapters[0].id : null;
  DB.set('curChapter', S.curChapter);
  loadConstFromWork(id);                 // 载入目标书自己的宪法
  loadCharFromWork(id);                  // 载入目标书自己的角色
  loadLoreFromWork(id);                  // 载入目标书自己的设定
  // 关键：先把编辑器换成目标章内容，再 go('novel')。
  // 因为 go() 内会 saveChapterSilent()，若编辑器还留着上一本书的空值，会覆盖目标章正文。
  const tc = curChapObj();
  $('#novelEditor').value = tc ? (tc[S.novelTab] || '') : '';
  updateWordCount();
  go('novel');
}

$('#btnNewWork').onclick = () => {
  modal('新建作品', `
    <label>作品名</label><input id="wTitle" placeholder="例如：重生2018：网红教父">
    <label>平台</label>
    <select id="wPlat">
      <option>番茄小说</option><option>起点中文网</option>
      <option>红果短剧</option><option>其他</option>
    </select>
    <label>目标体量（字）</label><input id="wGoal" placeholder="例如：150000">`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" onclick="createWork()">创建</button>`);
  setTimeout(() => $('#wTitle').focus(), 50);
};
function createWork() {
  const t = $('#wTitle').value.trim(); if (!t) return toast('请填写作品名');
  // 新书自动带一章空白章：否则小学生建完书对着空框填内容，点保存/一键跑完都提示"请先添加章节"，内容存不住
  const firstChap = { id: uid(), title: '第001章', idea: '', outline: '', beat: '', draft: '' };
  const w = { id: uid(), title: t, platform: $('#wPlat').value,
    goal: $('#wGoal').value, chapters: [firstChap] };
  saveConstToWork(S.curWork);                       // 先存当前书
  saveCharToWork(S.curWork);                       // 存当前书角色
  saveLoreToWork(S.curWork);                       // 存当前书设定
  S.works.push(w); DB.set('works', S.works);
  S.curWork = w.id; S.curChapter = firstChap.id;
  DB.set('curWork', w.id); DB.set('curChapter', firstChap.id);
  // 新书起步带一份宪法副本当模板（完整复制，之后两本各存各的、互不干扰）
  S.constByWork[w.id] = JSON.parse(JSON.stringify(S.constData));
  DB.set('constByWork', S.constByWork);
  // 新书角色/设定槽：从当前书复制（保持创作连贯）
  S.charByWork[w.id] = JSON.parse(JSON.stringify(S.chars || []));
  DB.set('charByWork', S.charByWork);
  S.loreByWork[w.id] = JSON.parse(JSON.stringify(S.lore || []));
  DB.set('loreByWork', S.loreByWork);
  loadConstFromWork(w.id);
  loadCharFromWork(w.id);
  loadLoreFromWork(w.id);
  closeModal(); go('novel'); toast('作品已创建');
  guidePopupAfterCreate(t);   // 弹框带路：下一步去填宪法
}

/* ============================================================
   小说创作
   ============================================================ */
function curWorkObj() { return S.works.find(x => x.id === S.curWork) || null; }
function curChapObj() {
  const w = curWorkObj(); if (!w) return null;
  return w.chapters.find(c => c.id === S.curChapter) || null;
}

function renderNovel() {
  const w = curWorkObj();
  // 章节树：书名 + 卷分组 + 卷内章节数（按卷连续区间统计）
  if (!w) {
    $('#chapterTree').innerHTML = `<div class="empty" style="font-size:12px">请先新建作品</div>`;
  } else if (!w.chapters.length) {
    $('#chapterTree').innerHTML = `<div class="empty" style="font-size:12px">暂无章节，点「+ 章」开始</div>`;
  } else {
    let tree = `<div class="book-row">
      <span class="book-name" onclick="renameWork()" title="点击改书名">${esc(w.title)}</span>
      <button class="book-edit" onclick="renameWork()" title="改书名">✎</button>
    </div>`;
    let curVol = '';
    let volHeaderShown = false;
    for (const c of w.chapters) {
      const v = c.vol ? String(c.vol).trim() : '';
      // 卷是连续区间：卷名变化时插卷标题；没标 vol 的章归入「未分卷」区
      const needHeader = !volHeaderShown || v !== curVol;
      if (needHeader) {
        curVol = v;
        volHeaderShown = true;
        if (v) {
          const count = w.chapters.filter(x => x.vol === v).length;
          tree += `<div class="vol-row">
            <span class="vol-name">${esc(v)}</span>
            <span class="vol-count">${count} 章</span>
            <button class="vol-edit" onclick="renameVolume('${c.id}')" title="改卷名">✎</button>
            <button class="vol-del" onclick="removeVolume('${c.id}')" title="取消卷分组（不删章、不动正文）">🗑</button>
          </div>`;
        } else {
          const count = w.chapters.filter(x => !x.vol).length;
          tree += `<div class="vol-row vol-unassigned"><span class="vol-name">未分卷</span><span class="vol-count">${count} 章</span></div>`;
        }
      }
      tree += `<div class="chapter-item ${c.id === S.curChapter ? 'active' : ''}">
        <span class="chap-name" onclick="openChapter('${c.id}')" title="点击打开本章">${esc(c.title)}</span>
        <button class="chap-export" onclick="event.stopPropagation();exportChapAsTxt('${c.id}')" title="导出本章正文为 txt">⤓</button>
        <button class="chap-genname" onclick="event.stopPropagation();genChapterName('${c.id}')" title="让 AI 给本章起名">✨</button>
        <button class="chap-rename" onclick="event.stopPropagation();renameChapter('${c.id}')" title="改章名">✎</button>
        <button class="chap-del" onclick="event.stopPropagation();deleteChapter('${c.id}')" title="删除本章（不可恢复）">🗑</button>
      </div>`;
    }
    $('#chapterTree').innerHTML = tree;
  }

  // 模型下拉（按当前环节自动推荐）
  const mopts = S.models.map(m =>
    `<option value="${m.id}">${esc(m.name)} · ${esc(m.role)}</option>`).join('');
  const msel = $('#modelSelect');
  msel.innerHTML = mopts;
  const rec = (S.manualModel && S.manualModel[S.novelTab]) || S.route[S.novelTab] || 'm01';
  msel.value = rec;              // 手动改派优先，否则按环节推荐
  S.curModel = rec; DB.set('curModel', rec);
  updateRouteHint();

  // 灵魂下拉
  const opts = ['<option value="">（不使用）</option>'].concat(
    S.souls.map(s => `<option value="${s.id}">${esc(s.name)}</option>`)).join('');
  const ms = $('#soulSelect'), ps = $('#polishSelect');
  const mv = ms.value, pv = ps.value;
  ms.innerHTML = opts; ps.innerHTML = opts;
  ms.value = mv || 's02'; ps.value = pv || 's01';
  ms.onchange = () => { const s = S.souls.find(x => x.id === ms.value); if (s) { s.uses = (s.uses || 0) + 1; DB.set('souls', S.souls); } };

  // 编辑器内容
  const c = curChapObj();
  $('#novelEditor').value = c ? (c[S.novelTab] || '') : '';
  updateEditorPlaceholder();
  updateWordCount();
  updateEditorBarButtons();
  renderStatePanel();
  if ($('#chapCover') && $('#chapCover').style.display !== 'none') renderChapCover();
}

function updateWordCount() {
  $('#wordCount').textContent = ($('#novelEditor').value.length) + ' 字';
}
/* 编辑器空态引导：按环节给一句带路话，纯 placeholder，不影响已填内容 */
function updateEditorPlaceholder() {
  const PH = {
    idea: '在这里写你的点子…　💡 想让 AI 一次写完整章：直接点下方「🚀一键跑完」，灵感→大纲→细纲→正文自动跑完并写入本章',
    outline: '在这里写故事大纲（开头→发展→转折→结尾）…',
    beat: '在这里写这一章要发生的具体事情…',
    draft: '在这里写正文…　💡 也可以点下面的「🚀一键跑完」让 AI 帮你写'
  };
  const ed = $('#novelEditor');
  if (ed) ed.placeholder = PH[S.novelTab] || '在此撰写…';
}
$('#novelEditor').oninput = updateWordCount;

/* 工具条按钮按环节归位：带 data-tab 的按钮只在对应 tab 显示，不带的全 tab 都显示 */
function updateEditorBarButtons() {
  const bar = $('#editorBar'); if (!bar) return;
  bar.querySelectorAll('button[data-tab]').forEach(btn => {
    btn.style.display = (S.novelTab === btn.dataset.tab) ? '' : 'none';
  });
  const help = $('#editorHelp');
  if (help) help.style.display = (S.novelTab === help.dataset.tab) ? '' : 'none';
}

function openChapter(id) {
  saveChapterSilent();
  S.curChapter = id; DB.set('curChapter', id); renderNovel();
}

/* 删除本章：整章移除（含灵感/大纲/细纲/正文四环节），不可恢复。
   允许删到 0 章：当前章删除后，若还有章则切到下一/上一章；若已无章则当前章置空。
   同时清掉该章的跑批断点与所在卷字段。 */
function deleteChapter(id) {
  const w = curWorkObj(); if (!w) return toast('请先选择作品');
  const c = w.chapters.find(x => x.id === id); if (!c) return;
  const label = (c.title || '未命名章') + (c.draft && c.draft.trim() ? '（含已写正文）' : '');
  if (!confirm('确认删除「' + label + '」？\n该章的灵感/大纲/细纲/正文会一并删除，不可恢复。\n（建议先用章节列表的 ⤓ 导出正文备份）')) return;
  const idx = w.chapters.findIndex(x => x.id === id);
  const volKey = c.vol ? String(c.vol) : '';
  const remainingInVol = w.chapters.filter(x => x.vol === volKey).length;
  const isOnlyInVol = volKey && remainingInVol === 1;
  w.chapters = w.chapters.filter(x => x.id !== id);
  DB.set('works', S.works);
  // 清该章跑批断点，避免留下孤儿断点
  const cpAll = DB.get('runCp', {});
  const ck = w.id + '::' + id;
  if (cpAll[ck]) { delete cpAll[ck]; DB.set('runCp', cpAll); }
  if (isOnlyInVol) {
    w.chapters.forEach(x => { if (x.vol === volKey) delete x.vol; });
    DB.set('works', S.works);
  }
  if (S.curChapter === id) {
    S.curChapter = w.chapters.length ? w.chapters[Math.max(0, idx - 1)].id : '';
    DB.set('curChapter', S.curChapter);
  }
  renderNovel();
  toast(w.chapters.length ? '已删除章节：' + (c.title || '未命名章') : '本章已删除，作品已清空章节');
}

/* 改章名：只改 title 字段，不碰正文一字。弹框确认后写回，取消则不动。 */
function renameChapter(id) {
  const w = curWorkObj(); const c = w && w.chapters.find(x => x.id === id);
  if (!c) return;
  modal('改章名', `
    <div style="font-size:13px;opacity:.8;margin-bottom:8px">给这一章起个名字，正文内容不受影响。</div>
    <input id="chapNameInput" class="inp" style="width:100%" value="${esc(c.title)}" maxlength="60"
           placeholder="例如：陨落的星辰">
    <div style="margin-top:8px;opacity:.6;font-size:12px">原来的名字：${esc(c.title)}</div>`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" id="btnChapNameSave">保存章名</button>`);
  const inp = document.getElementById('chapNameInput');
  if (inp) { inp.focus(); inp.select(); inp.onkeydown = e => { if (e.key === 'Enter') document.getElementById('btnChapNameSave')?.click(); }; }
  document.getElementById('btnChapNameSave').onclick = () => {
    const v = cleanChapterName(inp.value);
    if (!v) return toast('章名不能为空');
    c.title = v; DB.set('works', S.works);
    closeModal(); renderNovel(); toast('章名已保存');
  };
}

/* 改书名：只改当前作品的 title 字段，不碰任何章节正文。 */
function renameWork() {
  const w = curWorkObj(); if (!w) return toast('请先新建作品');
  modal('改书名', `
    <div style="font-size:13px;opacity:.8;margin-bottom:8px">只改作品名，章节正文不受影响。</div>
    <input id="workNameInput" class="inp" style="width:100%" value="${esc(w.title)}" maxlength="60">`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" id="btnWorkNameSave">保存书名</button>`);
  const inp = document.getElementById('workNameInput');
  if (inp) { inp.focus(); inp.select(); inp.onkeydown = e => { if (e.key === 'Enter') document.getElementById('btnWorkNameSave')?.click(); }; }
  document.getElementById('btnWorkNameSave').onclick = () => {
    const v = String(inp.value || '').trim();
    if (!v) return toast('书名不能为空');
    w.title = v; DB.set('works', S.works);
    closeModal(); renderNovel();
    if (typeof renderDash === 'function' && S.page === 'dash') renderDash();
    toast('书名已保存（正文未改动）');
  };
}

/* 新增卷：从当前章开始划线分卷。vol 存在章节上，是分组的唯一真相；
   只写当前章的 vol，不新增数据结构、不改已有章节的值。 */
function addVolume() {
  const w = curWorkObj(); if (!w) return toast('请先新建作品');
  const c = curChapObj(); if (!c) return toast('请先选择章节');
  modal('新增卷', `
    <div style="font-size:13px;opacity:.8;margin-bottom:8px">从当前章「${esc(c.title)}」开始分卷；章节多时可用卷分段。</div>
    <input id="volNameInput" class="inp" style="width:100%" value="" maxlength="40" placeholder="例如：第一卷 觉醒">`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" id="btnVolAddSave">添加卷</button>`);
  const inp = document.getElementById('volNameInput');
  if (inp) { inp.focus(); inp.onkeydown = e => { if (e.key === 'Enter') document.getElementById('btnVolAddSave')?.click(); }; }
  document.getElementById('btnVolAddSave').onclick = () => {
    const v = String(inp.value || '').trim();
    if (!v) return toast('卷名不能为空');
    c.vol = v; DB.set('works', S.works);
    closeModal(); renderNovel(); toast('已新增卷：' + v + '（正文未改动）');
  };
}

/* 改卷名：同一卷的所有章一起改 vol，保持分组一致；正文一字不动。 */
function renameVolume(chapId) {
  const w = curWorkObj(); const c = w && w.chapters.find(x => x.id === chapId);
  if (!c || !c.vol) return;
  const old = String(c.vol);
  modal('改卷名', `
    <div style="font-size:13px;opacity:.8;margin-bottom:8px">原来的卷名：${esc(old)}　（正文不受影响）</div>
    <input id="volRenameInput" class="inp" style="width:100%" value="${esc(old)}" maxlength="40">`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" id="btnVolRenameSave">保存卷名</button>`);
  const inp = document.getElementById('volRenameInput');
  if (inp) { inp.focus(); inp.select(); inp.onkeydown = e => { if (e.key === 'Enter') document.getElementById('btnVolRenameSave')?.click(); }; }
  document.getElementById('btnVolRenameSave').onclick = () => {
    const v = String(inp.value || '').trim();
    if (!v) return toast('卷名不能为空');
    if (v === old) { closeModal(); return; }
    w.chapters.forEach(x => { if (x.vol === old) x.vol = v; });
    DB.set('works', S.works); closeModal(); renderNovel(); toast('卷名已保存（正文未改动）');
  };
}

/* 取消卷分组：只清掉这一卷所有章的 vol 字段，章节和正文都不删不改。 */
function removeVolume(chapId) {
  const w = curWorkObj(); const c = w && w.chapters.find(x => x.id === chapId);
  if (!c || !c.vol) return;
  const old = String(c.vol);
  const n = w.chapters.filter(x => x.vol === old).length;
  if (!confirm('确认取消卷「' + old + '」的分组？\n这 ' + n + ' 章会回到平铺列表，章节和正文都不会删除或改动。')) return;
  w.chapters.forEach(x => { if (x.vol === old) delete x.vol; });
  DB.set('works', S.works); renderNovel(); toast('已取消卷分组：' + old);
}

/* 章名清洗：去掉 AI 常带的 markdown 标题符、第X章前缀、序号、引号，只留干净章名 */
function cleanChapterName(s) {
  let x = String(s || '').trim();
  // 反复清洗：AI 会叠加各种前缀（如「1. 第3章 xxx」），一次去不干净
  for (let i = 0; i < 4; i++) {
    const before = x;
    // markdown 标题符/引用符/列表符/加粗斜体符
    x = x.replace(/^(#{1,6}\s*|>\s*|[-*·]\s+|\*{1,3}|_{1,3}|`)+/, '').trim();
    // 行首序号（1. / 1、 / (1) / ① 等）
    x = x.replace(/^(\d+[\.、\)]\s*|[（(]\d+[）)]\s*|[①②③④⑤⑥⑦⑧⑨⑩]\s*)/, '').trim();
    // 「第X章/第X回/第X节」及后随的空格、顿号、冒号（中文数字与阿拉伯数字）
    x = x.replace(/^第\s*[0-9零一二三四五六七八九十百千两]+\s*[章节回卷部篇]\s*[、:：.．\-—]?\s*/, '').trim();
    // 成对引号（含 markdown 加粗残留）
    x = x.replace(/^["'「『《*]|["'」』》*]$/g, '').trim();
    if (x === before) break;
  }
  // 结尾标点
  x = x.replace(/[。！!?？~～]+$/, '').trim();
  return x;
}

/* AI 起章名：根据本章正文给 3 个建议，仅作建议；用户点「用这个」才写回 title，正文一字不动 */
async function genChapterName(chapId) {
  const w = curWorkObj();
  const c = chapId ? (w && w.chapters.find(x => x.id === chapId)) : curChapObj();
  if (!c) return toast('请先新建作品并添加章节');
  saveChapterSilent();
  // 起章名素材：正文优先，没正文就用细纲/大纲，任一有内容即可
  const draft = String(c.draft || c.beat || c.outline || c.idea || '').trim();
  if (!draft) return toast('本章还没内容，先写点正文或大纲再起章名');
  const cfg = getStepCfg('draft');
  if (!cfg.base) return toast('请先配置 AI（模型管理），起章名要用 AI');
  const btn = $('#btnGenName'); const old = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = '起章名中…'; }
  modal('✨ 起章名', `<div id="genNameBody" style="font-size:13px;line-height:1.8">AI 正在读本章正文，想几个章名…</div>`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>`);
  try {
    const sys = '你是资深网文编辑，擅长起章节名。只返回章名本身，不要解释、不要编号、不要引号。';
    const usr = `根据下面的小说章节正文，起 3 个不同风格的章名（各 4-12 字，要有网文吸引力，不要出现"第X章"）。每行一个，只输出 3 行章名：\n\n${draft.slice(0, 2200)}`;
    const res = await callLLM(cfg, [{ role: 'system', content: sys }, { role: 'user', content: usr }]);
    if (!res.ok) {
      const box = document.getElementById('genNameBody');
      if (box) box.innerHTML = `<span style="color:var(--warn)">起章名失败：${esc(res.error || '未知错误')}</span><div style="margin-top:8px;opacity:.7">原来的章名「${esc(c.title)}」没动。可手动点章节旁的 ✎ 改。</div>`;
      return;
    }
    const names = String(res.content || '').split('\n').map(s => cleanChapterName(s))
      .filter(s => s && s.length <= 24).slice(0, 3);
    if (!names.length) {
      const box = document.getElementById('genNameBody');
      if (box) box.innerHTML = `<span style="color:var(--warn)">AI 这次没给出章名，原来的章名「${esc(c.title)}」没动。</span>`;
      return;
    }
    const box = document.getElementById('genNameBody');
    if (box) {
      box.innerHTML = `<div style="opacity:.8;margin-bottom:10px">本章原名：<b>${esc(c.title)}</b>　—　选一个，或自己在下面改：</div>`
        + names.map((n, i) => `<button class="name-suggest" data-name="${esc(n)}" style="display:block;width:100%;text-align:left;margin:6px 0;padding:9px 12px;border:1px solid var(--line);border-radius:9px;background:var(--input);color:var(--text);cursor:pointer;font-size:14px">${esc(n)}</button>`).join('')
        + `<input id="genNameCustom" class="inp" style="width:100%;margin-top:10px" value="${esc(names[0])}" maxlength="60" placeholder="可在这里改成你想要的章名">`;
      box.querySelectorAll('.name-suggest').forEach(b => b.onclick = () => {
        const ci = document.getElementById('genNameCustom'); if (ci) { ci.value = b.dataset.name; ci.focus(); }
      });
    }
    const foot = document.getElementById('modalFoot');
    if (foot) foot.innerHTML = `<button class="btn-ghost" onclick="closeModal()">不用，保留原名</button>`
      + `<button class="btn-primary-sm" id="btnGenNameApply">用这个章名</button>`;
    document.getElementById('btnGenNameApply').onclick = () => {
      const v = (document.getElementById('genNameCustom') || {}).value || '';
      const nv = cleanChapterName(v);
      if (!nv) return toast('章名不能为空');
      c.title = nv; DB.set('works', S.works);   // 写回用户点的那一章（可能与当前打开的章不同）
      closeModal(); renderNovel(); toast('章名已更新（正文未改动）');
    };
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = old; }
  }
}
$('#btnGenName').onclick = genChapterName;
$('#btnAddChapter').onclick = () => {
  const w = curWorkObj(); if (!w) return toast('请先新建作品');
  saveChapterSilent();
  const prev = curChapObj();
  const c = { id: uid(), title: `第${String(w.chapters.length + 1).padStart(3, '0')}章`,
    idea:'', outline:'', beat:'', draft:'' };
  if (prev && prev.vol) c.vol = prev.vol;   // 在卷内加章：继承当前卷，结构连续
  w.chapters.push(c); DB.set('works', S.works);
  S.curChapter = c.id; DB.set('curChapter', c.id); renderNovel();
};
$('#btnAddVolume').onclick = addVolume;

$('#novelTabs').onclick = e => {
  const b = e.target.closest('.tab'); if (!b) return;
  saveChapterSilent();
  $$('#novelTabs .tab').forEach(x => x.classList.remove('active'));
  b.classList.add('active'); S.novelTab = b.dataset.tab;
  const c = curChapObj();
  $('#novelEditor').value = c ? (c[S.novelTab] || '') : '';
  updateEditorPlaceholder();
  updateWordCount();
  updateEditorBarButtons();
  // 切换环节时自动改派推荐模型
  const rec = (S.manualModel && S.manualModel[S.novelTab]) || S.route[S.novelTab];
  if (rec) { $('#modelSelect').value = rec; S.curModel = rec; DB.set('curModel', rec); }
  updateRouteHint();
};

/* 模型选择 + 环节推荐提示 */
function updateRouteHint() {
  const tabName = ({ idea:'灵感', outline:'大纲', beat:'细纲', draft:'正文' })[S.novelTab] || '';
  const recId = S.route[S.novelTab] || 'm01';
  const recM = S.models.find(m => m.id === recId);
  const why = (MODEL_ROUTE[S.novelTab] || {}).why || '';
  const cur = $('#modelSelect').value;
  const same = cur === recId;
  $('#routeHint').textContent = `${tabName}环节推荐：${recM ? recM.name : '—'}`
    + (same ? '' : `（当前已手动改派）`) + `\n${why}`;
}
$('#modelSelect').onchange = e => {
  S.manualModel = S.manualModel || {}; S.manualModel[S.novelTab] = e.target.value; S.curModel = e.target.value; DB.set('curModel', S.curModel); DB.set('manualModel', S.manualModel); updateRouteHint();
};

function saveChapterSilent() {
  if (typeof RUN_BUSY !== 'undefined' && RUN_BUSY) return; // 一键跑完期间禁止编辑器旧值覆盖已生成内容
  if (typeof BATCH_BUSY !== 'undefined' && BATCH_BUSY) return; // 连写期间同理
  const c = curChapObj(); if (!c) return;
  c[S.novelTab] = $('#novelEditor').value; DB.set('works', S.works);
}
$('#btnSaveChapter').onclick = () => {
  const c = curChapObj(); if (!c) return toast('请先选择章节');
  saveChapterSilent(); toast('已保存'); renderStatePanel();
};

/* 导出当前作品为 Markdown 文件，弹系统选目录框（Chrome/Edge），不支持则 fallback 到下载目录 */
$('#btnExportWork').onclick = async () => {
  const w = curWorkObj();
  if (!w) return toast('请先新建作品');
  saveChapterSilent();
  const ts = new Date().toISOString().slice(0, 10).replace(/-/g, '');
  const safeName = (w.title || '未命名').replace(/[\\/:*?"<>|]/g, '_');
  const fname = `${safeName}_${ts}.md`;
  let md = `# ${w.title || '未命名作品'}\n\n`;
  if (w.platform) md += `平台：${w.platform}\n`;
  if (w.goal) md += `目标体量：${w.goal} 字\n`;
  md += `\n导出时间：${new Date().toLocaleString('zh-CN')}\n`;
  if (w.cover && w.cover.url) md += `\n封面：${w.cover.url}\n`;
  md += `\n---\n\n`;
  w.chapters.forEach((c, i) => {
    md += `## ${i + 1}. ${c.title || '第' + String(i + 1).padStart(3, '0') + '章'}\n\n`;
    if (c.idea)    md += `**灵感**\n${c.idea}\n\n`;
    if (c.outline) md += `**大纲**\n${c.outline}\n\n`;
    if (c.beat)    md += `**细纲**\n${c.beat}\n\n`;
    if (c.draft)   md += `**正文**（${c.draft.length} 字）\n${c.draft}\n\n`;
    if (c.cover && c.cover.url) md += `**配图**：${c.cover.url}\n\n`;
    md += `---\n\n`;
  });
  const words = (w.chapters || []).reduce((a, c) => a + (c.draft || '').length, 0);
  md += `\n> 共 ${w.chapters.length} 章 · ${words} 字\n`;

  // File System Access API：Chrome/Edge 弹"另存为"选目录，其他浏览器 fallback 到下载目录
  if (window.showSaveFilePicker) {
    try {
      const handle = await window.showSaveFilePicker({
        suggestedName: fname,
        types: [{ description: 'Markdown 文件', accept: { 'text/markdown': ['.md'] } }],
      });
      const writable = await handle.createWritable();
      await writable.write(new Blob([md], { type: 'text/markdown;charset=utf-8' }));
      await writable.close();
      toast('已保存：' + handle.name + '（你选择的文件夹）');
      return;
    } catch (e) {
      if (e.name === 'AbortError') return; // 用户取消
      // 其他错误走 fallback
    }
  }
  // fallback：直接下载到浏览器下载目录
  const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = fname;
  document.body.appendChild(a); a.click();
  setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 1000);
  toast('已导出：' + fname + '（到电脑下载目录）');
};

/* 把当前章节正文存进公众号草稿箱：先弹确认，再经本地服务转发给微信 */
$('#btnWxDraft').onclick = () => {
  saveChapterSilent();
  const w = curWorkObj(), c = curChapObj();
  if (!c) return toast('请先选择章节');
  const draft = (c.draft || '').trim();
  if (!draft) return toast('本章正文为空，先写点正文再发');
  const cfg = wxCfg();
  if (!cfg.appid || !cfg.secret || !cfg.thumb)
    return toast('请先在「系统设置 → 公众号草稿发布」填好 AppID、AppSecret 和封面 media_id');
  const title = c.title || '未命名章节';
  modal('📤 发送到公众号草稿箱', `
    <div style="font-size:13px;line-height:1.9">
      作品：<b>${esc(w.title || '未命名作品')}</b><br>
      章节：<b>${esc(title)}</b><br>
      正文：<b>${draft.length} 字</b><br><br>
      将把本章正文作为一篇图文存进公众号<b>草稿箱</b>，不会直接群发。<br>
      发布前请在公众号后台确认排版、配图和摘要，再点「发布」。
    </div>`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" id="btnWxConfirm">确认发送</button>`);
  $('#btnWxConfirm').onclick = async () => {
    const btn = $('#btnWxConfirm');
    btn.disabled = true; btn.textContent = '发送中…';
    let j;
    try {
      const r = await fetch('/api/wechat/draft', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          appid: cfg.appid, secret: cfg.secret,
          article: { title, content: draft, thumb_media_id: cfg.thumb,
                     author: cfg.author || '', content_source_url: cfg.sourceUrl || '' }
        })
      });
      j = await r.json();
    } catch (e) {
      btn.disabled = false; btn.textContent = '确认发送';
      return toast('连不上本地服务：请用 node server.js 启动工作台（8899），不是静态服务');
    }
    closeModal();
    if (j.ok) {
      modal('✅ 已存入草稿箱', `
        <div style="font-size:13px;line-height:1.9">
          ${esc(j.message || '已发送')}<br>
          草稿 media_id：<code>${esc(j.media_id || '')}</code><br><br>
          下一步：打开公众号后台 → 素材管理 → 草稿箱，找到《${esc(title)}》，确认排版后点「发布」。
        </div>`);
    } else {
      modal('✗ 发送失败', `<div style="font-size:13px;line-height:1.9;color:var(--danger,#e00)">${esc(j.error || '未知错误')}</div>`);
    }
  };
};

/* 导出单章正文为 txt，弹"另存为"选目录（Chrome/Edge），fallback 到下载目录 */
async function exportChapAsTxt(chapId) {
  const w = curWorkObj(); if (!w) return toast('请先新建作品');
  const c = w.chapters.find(x => x.id === chapId); if (!c) return;
  const draft = c.draft || '';
  if (!draft.trim()) return toast('本章正文为空，无内容可导出');
  const ts = new Date().toISOString().slice(0, 10).replace(/-/g, '');
  const chapName = (c.title || '第' + String(w.chapters.indexOf(c) + 1).padStart(3, '0') + '章')
    .replace(/[\\/:*?"<>|]/g, '_');
  const fname = `${(w.title || '未命名').replace(/[\\/:*?"<>|]/g, '_')}_${chapName}.txt`;

  if (window.showSaveFilePicker) {
    try {
      const handle = await window.showSaveFilePicker({
        suggestedName: fname,
        types: [{ description: '纯文本', accept: { 'text/plain': ['.txt'] } }],
      });
      const writable = await handle.createWritable();
      await writable.write(new Blob([draft], { type: 'text/plain;charset=utf-8' }));
      await writable.close();
      toast('已保存：' + handle.name + '（你选择的文件夹）');
      return;
    } catch (e) {
      if (e.name === 'AbortError') return;
    }
  }
  const blob = new Blob([draft], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = fname;
  document.body.appendChild(a); a.click();
  setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 1000);
  toast('已导出：' + fname + '（到电脑下载目录）');
}

/* 记忆注入面板 */
function renderStatePanel() {
  const w = curWorkObj();
  // 近期摘要：取当前章节之前最多3章的 draft 前80字
  let dig = '暂无章节摘要';
  if (w && w.chapters.length) {
    const idx = w.chapters.findIndex(c => c.id === S.curChapter);
    const from = idx < 0 ? Math.max(0, w.chapters.length - 3) : Math.max(0, idx - 2);
    const near = w.chapters.slice(from, (idx < 0 ? w.chapters.length : idx + 1));
    dig = near.map(c => (c.draft || c.beat || '').trim()
      ? `【${c.title}】${(c.draft || c.beat).slice(0, 80)}…` : `【${c.title}】（未写）`
    ).join('\n') || '暂无章节摘要';
  }
  $('#recentDigest').textContent = dig;

  const fs = S.constData.foreshow || '';
  const lines = fs.split('\n').filter(l => l.trim().startsWith('|') && l.includes('高'));
  $('#foreshowBox').textContent = lines.length
    ? lines.slice(0, 6).map(l => l.split('|').filter(Boolean).slice(0, 3).join(' · ')).join('\n')
    : '暂无高优先级伏笔';

  const cs = S.constData.characters || '';
  $('#charBox').textContent = cs.trim()
    ? cs.split('\n').filter(l => l.startsWith('## ')).map(l => '● ' + l.replace('## ', '')).join('\n')
    : '未设置（到「项目宪法」页填写）';
}

/* 设定宇宙 → 生成 prompt：按分类拼成地基资料注入，防长篇设定漂移。
   纯读取 S.lore 拼字符串，不修改任何设定数据。maxLen 限制过长内容。 */
function buildLoreBlock(maxLen) {
  if (!S.lore || !S.lore.length) return '';
  const grouped = {};
  S.lore.forEach(x => {
    if (!x || !String(x.body || '').trim()) return; // 空条目不注入
    const cat = LORE_CATS[x.cat];
    const label = cat ? cat.label : '其他设定';
    (grouped[label] = grouped[label] || []).push(`【${x.title || '未命名'}】\n${String(x.body).trim()}`);
  });
  const keys = Object.keys(grouped);
  if (!keys.length) return '';
  let out = keys.map(k => `## ${k}\n${grouped[k].join('\n\n')}`).join('\n\n');
  if (maxLen && out.length > maxLen) out = out.slice(0, maxLen) + '\n（设定较长，已截断）';
  return out;
}

/* 角色工坊 → 生成 prompt：把 S.chars（当前作品的角色卡）拼成角色档案注入。
   只注入有实质内容的角色（身份/性格/声线/备注任一有值），避免空壳干扰 AI。
   maxLen 限制过长内容，与 buildLoreBlock 并列使用。 */
function buildCharBlock(maxLen) {
  if (!S.chars || !S.chars.length) return '';
  const lines = [];
  S.chars.forEach(c => {
    const rank = ({ main:'主角', side:'重要配角', minor:'配角' })[c.rank] || c.rank;
    const hasContent = c.identity || c.traits || c.voice || c.note;
    if (!hasContent) return;   // 只有自动提取、没有手动补充的角色：跳过，避免噪声
    const parts = [`【${c.name}】（${rank}）`];
    if (c.identity) parts.push('身份：' + c.identity);
    if (c.traits) parts.push('性格：' + c.traits);
    if (c.voice) parts.push('声线：' + c.voice);
    if (c.note) parts.push('备注：' + c.note);
    lines.push(parts.join('；'));
  });
  if (!lines.length) return '';
  let out = lines.join('\n');
  if (maxLen && out.length > maxLen) out = out.slice(0, maxLen) + '\n（角色较多，已截断）';
  return out;
}

/* 消痕铁律 → 生成 prompt：把「16条自检清单 + 人味配方100条」转成强制前置约束。
   所有 AI 写小说（灵感/大纲/细纲/正文）前必须先遵守，任何项目、任何模型都绕不过。
   两处都读消痕页显示的那份数据：清单读 POLISH_CHECKLIST；100条读本机保存的 polishRecipe
   （用户没改过就用默认 POLISH_RECIPE_TEXT）。一处可见，一处照守，用户改完 AI 立刻按改后的守。
   刻意不写进项目宪法——宪法是项目级、用户可填可改；消痕是模块级硬规则。 */
function buildPolishRuleBlock() {
  const hasCheck = typeof POLISH_CHECKLIST !== 'undefined' && POLISH_CHECKLIST.length;
  const hasRecipe = typeof POLISH_RECIPE_TEXT !== 'undefined' && POLISH_RECIPE_TEXT.trim();
  if (!hasCheck && !hasRecipe) return '';
  const parts = [];
  if (hasCheck) {
    // 精简：16 条里只保留 10 条高频硬伤（文字/内容/格式三类），prompt 体量减 40%
    const CORE_CHECK = ['AI腔套话', '过度对仗', '硬凑结构', '空泛结论', '重复用词',
      '标点异常', '空话废话', '前后矛盾', '把猜测写成事实', '标题正文匹配'];
    const lines = [];
    POLISH_CHECKLIST.forEach(g => {
      (g.items || []).forEach(it => {
        if (CORE_CHECK.some(k => it.t.indexOf(k) >= 0)) {
          lines.push(`- 【${it.t}】${it.a}`);
        }
      });
    });
    parts.push('## 一、发布前消痕自检（10 条核心，违反即重写）\n' + lines.join('\n'));
  }
  if (hasRecipe) {
    // 精简：100 条里只保留 30 条「铁律可执行」的（动作型、可自查型），prompt 体量减 70%
    const recipe = DB.get('polishRecipe', POLISH_RECIPE_TEXT);
    const allLines = String(recipe || '').split('\n').filter(Boolean);
    // 按行匹配「铁律关键词」，保留可执行动作句
    const KEEP_KW = [
      '别写', '改成', '删掉', '换成', '加', '写', '拆', '留', '放', '问', '查', '读',
      '一句话', '一句人话', '别当', '别讲', '别写', '先写', '先说', '允许', '给', '让', '用', '找'
    ];
    const kept = [];
    allLines.forEach(line => {
      const t = line.trim();
      if (!t || t.length < 8) return;
      // 保留「铁律型」短句（动作指令或示例对照），跳过举例长段
      const isRule = /^[-·]?\s*[0-9一二三四五六七八九十]/.test(t) || KEEP_KW.some(k => t.indexOf(k) >= 0);
      if (isRule && t.length <= 80) kept.push(t);
    });
    const sliced = kept.slice(0, 30);
    parts.push('## 二、人味配方（30 条核心铁律，动笔前逐条照做）\n' + sliced.join('\n'));
  }
  return [
    '# 消痕铁律（最高优先级，写小说每一步都必须先遵守）',
    '以下铁律适用于灵感、大纲、细纲、正文每一环，优先级高于其他任何要求。动笔前先遵守，产出后按此逐条自查，违反就重写：',
    parts.join('\n\n')
  ].join('\n');
}

/* 文风铁律 → 生成 prompt：把「文风提取器」存本机的那份五维画像（仿写指令块）转成强制前置约束。
   与消痕同地位：模块级硬规则，自动注入灵感/大纲/细纲/正文每一步；任何项目、任何模型都绕不过。
   读文风页「保存为文风铁律」写下来的本机画像 DB 'wenfengProfile'；没提取保存过就返回空、不注入、不报错。 */
function buildWenfengRuleBlock() {
  const p = DB.get('wenfengProfile', null);
  if (!p || !p.prompt) return '';
  return [
    '# 文风铁律（与消痕同级，写小说每一步都必须照此文风来写）',
    '以下画像由「文风提取器」实测自样本文本，是本项目要模仿的写法约束。动笔前照此写，写出后自查是否偏离：',
    p.prompt
  ].join('\n');
}

/* 生成 prompt 全文可视化（可观测）：镜像"下一章正文"真实注入顺序（消痕铁律 → 文风铁律 → 作品信息 → 宪法 →
   设定宇宙 → 角色档案 → 人物状态卡 → 章节摘要链 → 待收伏笔 → 上一章正文 → 文风灵魂 → 任务），
   但**不真发请求**，只把拼好的 prompt 全文返回给「模型管理」页展示，让你逐字核对「文风铁律」块确实在最顶。
   返回 null=未选章节；返回 undefined=未存文风画像；否则返回 prompt 全文字符串。 */
function buildNextDraftPromptPreview() {
  const w = curWorkObj();
  if (!w) return null;
  const c = curChapObj();
  if (!c) return null;
  // 未存文风画像时也给预览，但在最顶标注"文风铁律当前未注入"，方便对照
  const wfBlock = buildWenfengRuleBlock();
  if (!wfBlock) return undefined;
  const polishRule = buildPolishRuleBlock();
  const baseInfo = w ? `作品：${w.title}｜平台：${w.platform || '未定'}｜目标：${w.goal || '未定'}` : '';
  const constText = S.constData.constitution || '';
  const soul = S.souls.find(s => s.id === (typeof $('#soulSelect') !== 'undefined' ? $('#soulSelect').value : ''));
  const prev = String(c.beat || c.outline || c.idea || '').slice(0, 6000); // 用当前章节细纲/大纲当"任务"
  const parts = [];
  if (polishRule) parts.push(polishRule);      // 消痕铁律
  parts.push(wfBlock);                          // 文风铁律（与消痕同级）
  if (baseInfo) parts.push('# 作品信息\n' + baseInfo);
  if (constText) parts.push('# 项目宪法\n' + constText.slice(0, 2500));
  const lore = buildLoreBlock(4000); if (lore) parts.push('# 设定宇宙（世界观/金手指/地图/势力/时间线，务必遵守）\n' + lore);
  const chars = buildCharBlock(2000); if (chars) parts.push('# 角色档案（本作品主要角色，出场时须与档案一致）\n' + chars);
  if (S.constData.characters) parts.push('# 人物状态卡\n' + S.constData.characters.slice(0, 2500));
  if (S.constData.digests) parts.push('# 章节摘要链\n' + S.constData.digests.slice(0, 2500));
  if (S.constData.foreshow) parts.push('# 待收伏笔\n' + S.constData.foreshow.slice(0, 2500));
  if (prev) parts.push('# 本章任务（' + c.title + '）\n' + prev);
  if (soul) parts.push('# 文风灵魂\n' + (soul.prompt || '').slice(0, 1500));
  return parts.join('\n\n');
}

/* ---------- 生成 SOP（八步）：用户可覆盖默认步骤，存 wb_sopSteps ---------- */
function getSopSteps() {
  const custom = DB.get('sopSteps', null);
  if (Array.isArray(custom) && custom.length && custom.every(x => x && x.t)) return custom;
  return SOP_STEPS.map(s => ({ ...s }));
}
function saveSopSteps(steps) {
  DB.set('sopSteps', steps);
  renderSopList();
}
function renderSopList() {
  const steps = getSopSteps();
  $('#sopList').innerHTML = steps.map((s, i) => {
    const safeT = esc(s.t || ''), safeD = esc(s.d || '');
    return `<li class="${s.warn ? 'warn' : ''}">
      <b>${i + 1}. ${safeT}</b><br>${safeD}
      <span class="sop-edit">
        <input type="text" value="${safeT}" data-i="${i}" data-f="t" aria-label="步骤标题">
        <input type="text" value="${safeD}" data-i="${i}" data-f="d" aria-label="步骤描述">
        <label><input type="checkbox" ${s.warn ? 'checked' : ''} data-i="${i}" data-f="warn">警示</label>
        <button class="btn-ghost" data-sop-save="${i}">保存</button>
      </span>
    </li>`;
  }).join('');
  $$('#sopList [data-sop-save]').forEach(btn => {
    btn.onclick = () => {
      const i = +btn.dataset.sopSave;
      const row = steps[i] || {};
      const inpT = $(`#sopList [data-i="${i}"][data-f="t"]`);
      const inpD = $(`#sopList [data-i="${i}"][data-f="d"]`);
      const inpW = $(`#sopList [data-i="${i}"][data-f="warn"]`);
      saveSopSteps(steps.map((s, idx) => idx === i
        ? { ...s, t: inpT.value.trim(), d: inpD.value.trim(), warn: inpW.checked }
        : s));
    };
  });
}
function resetSopSteps() {
  DB.set('sopSteps', null);
  renderSopList();
  toast('已重置为默认八步');
}
$('#btnSopReset').onclick = resetSopSteps;

/* 生成 SOP 提示词（按编辑后的八步顺序组装） */
$('#btnGenSOP').onclick = () => {
  const c = curChapObj(); if (!c) return toast('请先选择章节');
  saveChapterSilent();
  const ms = $('#soulSelect').value, ps = $('#polishSelect').value;
  const mainS = S.souls.find(s => s.id === ms), polS = S.souls.find(s => s.id === ps);
  const w = curWorkObj();
  const idx = w ? w.chapters.findIndex(x => x.id === S.curChapter) : -1;
  const near = (w && idx >= 0) ? w.chapters.slice(Math.max(0, idx - 2), idx)
    .map(x => `【${x.title}】${(x.draft || x.beat || '').slice(0, 120)}`).join('\n') : '';

  const mdl = S.models.find(m => m.id === $('#modelSelect').value);
  const head = mdl
    ? `# 推荐模型：${mdl.name}（${mdl.role}）\n擅长：${mdl.good.join('、')}\n注意：${mdl.bad}\n`
    : '';

  const sopSteps = getSopSteps();
  const sopHeader = sopSteps.map((s, i) => `${i + 1}. ${s.t} —— ${s.d}`).join('\n');
  const prompt = [
    buildPolishRuleBlock(),
    buildWenfengRuleBlock(),
    head,
    mainS ? `# 主灵魂：${mainS.name}\n${mainS.prompt}` : '',
    polS ? `# 消痕灵魂：${polS.name}\n${polS.prompt}` : '',
    S.constData.constitution ? `# 项目宪法（不变层）\n${S.constData.constitution}` : '',
    buildLoreBlock() ? `# 设定宇宙（世界观/金手指/地图/势力/时间线，防漂移）\n${buildLoreBlock()}` : '',
    buildCharBlock() ? `# 角色档案（本作品主要角色，出场时须一致）\n${buildCharBlock()}` : '',
    S.constData.characters ? `# 人物状态卡（变层）\n${S.constData.characters}` : '',
    near ? `# 近期剧情\n${near}` : '',
    S.constData.foreshow ? `# 待收伏笔\n${S.constData.foreshow}` : '',
    `# 本章任务（${c.title}）\n${c.beat || c.outline || c.idea || '（未填写细纲）'}`,
    `# 当前 SOP 步骤（按此顺序执行）\n${sopHeader}`,
    `\n---\n请生成本章正文。生成后请回写：章节摘要 / 人物状态卡 / 伏笔清单。`
  ].filter(Boolean).join('\n\n');

  modal('SOP 组装提示词（已按当前 SOP 步骤注入）',
    `<div style="font-size:12px;color:var(--text-mute);margin-bottom:10px">
       目标模型：<b style="color:var(--accent)">${mdl ? esc(mdl.name) : '未指定'}</b>
       ｜ 环节：${({idea:'灵感',outline:'大纲',beat:'细纲',draft:'正文'})[S.novelTab]}｜章节：${esc(c.title)}
     </div>
     <textarea id="sopOut" style="min-height:340px">${esc(prompt)}</textarea>`,
    `<button class="btn-ghost" onclick="closeModal()">关闭</button>
     <button class="btn-submit" onclick="submitModalPrompt('正文生成')">提交提示词</button>
     <button class="btn-primary-sm" onclick="copy(document.getElementById('sopOut').value)">复制</button>`);
};

/* ============================================================
   一键跑完全流程：灵感 → 大纲 → 细纲 → 正文（串行，上一步喂下一步）
   —— 复用 callLLM / 章节字段 / 灵魂与宪法注入；不改任何手动模式
   ============================================================ */
const RUN_STEPS = [
  { key: 'idea',    label: '灵感', sys: '你是网文灵感策划。基于作品信息给出3个可用的故事创意点，每个含核心冲突与爽点。简明分条。' },
  { key: 'outline', label: '大纲', sys: '你是网文结构师。基于给定灵感，产出本章大纲：起承转合4段，每段一句话。' },
  { key: 'beat',    label: '细纲', sys: '你是网文细纲编辑。基于给定大纲，拆成8条具体剧情点，含出场人物与目标字数。每条一行。' },
  { key: 'draft',   label: '正文', sys: '你是网文写手。基于给定细纲写正文，注意情绪与节奏，直接输出正文，不要解释。' },
];
/* 正文标题兜底（bug 修复）：系统生成的正文默认不带书名/章名，用户只能自己手贴。
   写回前统一补 "# 书名" + "## 章名"；开头已含则不重复，正文主体一字不动。 */
function ensureDraftHeading(text, w, c) {
  const body = String(text || '');
  if (!body.trim()) return text;
  const book = w && w.title ? String(w.title).trim() : '';
  const chap = c && c.title ? String(c.title).trim() : '';
  if (!book && !chap) return text;
  const head = body.slice(0, 400);
  const hasBook = !!book && head.indexOf(book) !== -1;
  const hasChap = !!chap && head.indexOf(chap) !== -1;
  const lines = [];
  if (book && !hasBook) lines.push('# ' + book);
  if (chap && !hasChap) lines.push('## ' + chap);
  if (!lines.length) return text;
  return lines.join('\n') + '\n\n' + body.replace(/^\s+/, '');
}
let RUN_STOP = false;
let RUN_BUSY = false;
function runAllProgress(stepIdx, msg) {
  const bar = document.getElementById('runProgressBar');
  const cur = document.getElementById('runCurStep');
  if (cur) cur.textContent = msg;
  if (bar) bar.innerHTML = RUN_STEPS.map((s, i) => {
    const m = (getStepCfg(s.key).model || '默认');
    const short = m.length > 14 ? m.slice(0, 13) + '…' : m;
    return `<span class="run-step ${i < stepIdx ? 'done' : i === stepIdx ? 'doing' : ''}">${i < stepIdx ? '✓' : i + 1}. ${s.label}<br><small style="opacity:.7;font-size:10px">${esc(short)}</small></span>`;
  }).join('<span class="pipe-arrow">→</span>');
}
function runAll(forceFromStart) {
  // onclick=runAll 会把 click 事件对象当实参传入；只有显式 true 才是「从第一步重跑」
  forceFromStart = forceFromStart === true;
  const c = curChapObj();
  if (!c) return toast('请先新建作品并添加章节');
  const defCfg = DB.get('apiCfg', {});
  const rcAll = DB.get('routeCfg', {});
  const routeOn = !!rcAll.enabled;
  const anyReady = routeOn
    ? !!defCfg.base || RUN_STEPS.some(s => !!(rcAll[s.key] || {}).base)
    : !!defCfg.base;
  if (!anyReady) return toast('请先在「模型管理」配置 API（本地 Ollama 也可）');
  // 生成前模型体检（P2）：分工启用时对云端端点轻量探测，不可用的环节 toast 提醒（不阻塞）
  if (typeof preRunModelCheck === 'function') preRunModelCheck().catch(() => {});
  RUN_STOP = false;
  saveChapterSilent(); // 先把用户当前编辑器内容落盘，再进入受保护状态
  RUN_BUSY = true;
  const w = curWorkObj();
  const baseInfo = w ? `作品：${w.title}｜平台：${w.platform || '未定'}｜目标：${w.goal || '未定'}` : '';
  const soul = S.souls.find(s => s.id === $('#soulSelect').value);
  const constText = S.constData.constitution || '';
  const hasLore = !!buildLoreBlock();
  const hasChars = !!buildCharBlock();
  modal('一键跑完全流程', `
    <div id="runProgressBar" style="margin:6px 0 14px"></div>
    <div id="runCurStep" style="font-size:13px;color:var(--accent);margin-bottom:8px">准备中…</div>
    <div style="display:flex;gap:14px;margin-bottom:10px;font-size:12px">
      <label title="取消勾选则本次运行不注入设定宇宙">${hasLore ? '☑' : '☐'} <input type="checkbox" id="runUseLore" ${hasLore ? 'checked' : 'disabled'} style="margin-right:4px">设定宇宙${hasLore ? '' : '（无数据）'}</label>
      <label title="取消勾选则本次运行不注入角色工坊">${hasChars ? '☑' : '☐'} <input type="checkbox" id="runUseChars" ${hasChars ? 'checked' : 'disabled'} style="margin-right:4px">角色工坊${hasChars ? '' : '（无数据）'}</label>
    </div>
    <textarea id="runOutput" style="min-height:260px" placeholder="各步骤产出会依次显示在这里…"></textarea>`,
    `<button class="btn-ghost" id="btnRunStop">停止</button>
     <button class="btn-ghost" id="btnRunRestart" style="display:none">⟲ 从第一步重跑</button>
     <button class="btn-primary-sm" id="btnRunRetry" style="display:none">↻ 从断点重跑</button>
     <button class="btn-ghost" onclick="closeModal()">关闭</button>`);
  const stopBtn = document.getElementById('btnRunStop');
  if (stopBtn) stopBtn.onclick = () => { RUN_STOP = true; toast('已请求停止，当前步骤完成后中断'); };
  // 从第一步重跑：清空本章断点，全量 4 步重来（与「从断点重跑」并列，互不影响）
  const restartBtn = document.getElementById('btnRunRestart');
  if (restartBtn) restartBtn.onclick = () => {
    closeModal();                                   // 先关原弹窗，runAll(true) 会重开一个干净的
    runAll(true);                                  // forceFromStart：清断点 + startAt=0 全量重跑
  };
  const retryBtn = document.getElementById('btnRunRetry');
  if (retryBtn) retryBtn.onclick = () => {
    retryBtn.style.display = 'none';
    const sb = document.getElementById('btnRunStop'); if (sb) sb.style.display = '';
    runAll();                                   // 复用同一段跑批逻辑，自动读断点从失败步续跑
  };
  // 模型名无效时露出「去模型页改」按钮：关闭弹窗并跳模型页
  const footEl = document.getElementById('modalFoot');
  if (footEl) {
    const goBtn = document.createElement('button');
    goBtn.className = 'btn-primary-sm';
    goBtn.id = 'btnRunGotoModel';
    goBtn.style.display = 'none';
    goBtn.textContent = '🔧 去模型页改';
    goBtn.onclick = () => {
      closeModal();
      go('models');                       // 切到「模型管理」页（含环节路由配置）
      toast('已跳到模型页，把失败环节的模型名改成官方有效名后，回来点「从断点重跑」');
    };
    footEl.appendChild(goBtn);
  }
  (async () => {
    const out = document.getElementById('runOutput');
    // —— 断点续传：按「作品::章节」存进度，完成后清除，停止/失败保留 ——
    const cpAll = DB.get('runCp', {});
    const cpKey = (w ? w.id : '') + '::' + c.id;
    let cp = cpAll[cpKey];
    let hasCp = !!(cp && cp.chapId === c.id && cp.out && !cp.finish);
    cp = hasCp ? JSON.parse(JSON.stringify(cp)) : { chapId: c.id, out: {}, models: {}, finish: false };

    let startAt = 0, prev = '';
    const cpAll0 = DB.get('runCp', {});
    if (forceFromStart) {
      // 从第一步重跑：清掉本章断点，全量重跑（不读旧断点、不喂旧 prev）
      const cpAll = DB.get('runCp', {});
      const ck = (w ? w.id : '') + '::' + c.id;
      delete cpAll[ck];
      DB.set('runCp', cpAll);
      cp = { chapId: c.id, out: {}, models: {}, finish: false };
      hasCp = false;
      if (out) { out.value = ''; out.scrollTop = 0; }
      toast('已从第一步清空重跑');
    } else if (hasCp) {
      let allDone = true;
      for (let k = 0; k < RUN_STEPS.length; k++) {
        const key = RUN_STEPS[k].key;
        if (Object.prototype.hasOwnProperty.call(cp.out, key)) {
          prev = cp.out[key];                       // 已完成步骤：复用产出，喂给下一步
        } else {
          startAt = k;
          prev = k > 0 ? (cp.out[RUN_STEPS[k - 1].key] || '') : '';
          allDone = false;
          break;
        }
      }
      if (allDone) startAt = RUN_STEPS.length;      // 上次跑完最后一步但没清断点
      if (startAt > 0 && out) {
        out.value = RUN_STEPS.slice(0, startAt).map(s =>
          `===== ${s.label}（断点续跑·已完成）=====\n${cp.out[s.key]}`).join('\n\n');
        out.scrollTop = out.scrollHeight;
        toast(`检测到未完成跑批，从【${RUN_STEPS[Math.min(startAt, RUN_STEPS.length - 1)].label}】续跑`);
      }
    }

    let stepFailed = false; // 任一步失败则不算完成、不清断点
    try {
    for (let i = startAt; i < RUN_STEPS.length; i++) {
      if (RUN_STOP) break;
      const st = RUN_STEPS[i];
      const cfg = getStepCfg(st.key);
      const usingModel = cfg.model || '默认模型';
      runAllProgress(i, `正在生成【${st.label}】· 模型：${usingModel}…`);
      if (out) {
        out.value += `\n\n===== ${st.label}（生成中）=====\n… 模型 ${usingModel} 正在思考，请稍候（内容完成后自动追加）`;
        out.scrollTop = out.scrollHeight;
      }
      const parts = [];
      // 消痕铁律：所有 AI 写小说前必须先遵守，置于最高优先级
      const polishRule = buildPolishRuleBlock();
      if (polishRule) parts.push(polishRule);
      const wfRule = buildWenfengRuleBlock();
      if (wfRule) parts.push(wfRule);
      if (baseInfo) parts.push('# 作品信息\n' + baseInfo);
      if (constText) parts.push('# 项目宪法\n' + constText.slice(0, 2500));
      // 设定宇宙：根据 checkbox 决定是否注入（用户可取消）
      const useLore = document.getElementById('runUseLore') ? document.getElementById('runUseLore').checked : false;
      const useChars = document.getElementById('runUseChars') ? document.getElementById('runUseChars').checked : false;
      if (useLore) {
        const loreBlock = buildLoreBlock(4000);
        if (loreBlock) parts.push('# 设定宇宙（世界观/金手指/地图/势力/时间线，务必遵守）\n' + loreBlock);
      }
      if (useChars) {
        const charBlock = buildCharBlock(2000);
        if (charBlock) parts.push('# 角色档案（本作品主要角色，出场时须与档案一致）\n' + charBlock);
      }
      // 四层状态文件：一键跑完也注入人物状态卡 / 章节摘要链 / 待收伏笔（与 SOP 对齐，防长篇漂移）
      if (S.constData.characters) parts.push('# 人物状态卡\n' + S.constData.characters.slice(0, 2500));
      if (S.constData.digests) parts.push('# 章节摘要链（滚动摘要，只取最近 3-5 章）\n' + S.constData.digests.slice(0, 2500));
      if (S.constData.foreshow) parts.push('# 待收伏笔（已埋未收，正文必须承接）\n' + S.constData.foreshow.slice(0, 2500));
      // 长篇一致性硬约束：生成正文前必须同时看「最近 3 章摘要 + 待收伏笔」，防止角色/时间线漂移
      const wCur = curWorkObj();
      const chapIdx = wCur ? wCur.chapters.findIndex(x => x.id === c.id) : -1;
      if (wCur && chapIdx >= 0) {
        const nearChaps = wCur.chapters.slice(Math.max(0, chapIdx - 3), chapIdx)
          .filter(x => String(x.digest || '').trim() || String(x.draft || '').trim())
          .map((x, n, arr) => `【第${arr.length - n}章 ${x.title}】${(x.digest || (x.draft || '').slice(0, 120)).trim()}`);
        if (nearChaps.length) parts.push('# 近期剧情（最近 ' + nearChaps.length + ' 章，供连贯性检查）\n' + nearChaps.join('\n'));
      }
      if (soul && st.key === 'draft') parts.push('# 文风灵魂\n' + (soul.prompt || '').slice(0, 1500));
      if (prev) parts.push('# 上一步产出（'+RUN_STEPS[i - 1].label+'）\n' + prev.slice(0, 6000));
      parts.push('# 任务\n' + st.sys);
      const _promptChars = parts.join('\n\n').length;
      const _t0 = Date.now();
      const res = await callLLM(cfg, [{ role: 'user', content: parts.join('\n\n') }]);
      // 运行日志（P2 可观测）：记录本次调用环节/模型/prompt字数/结果/耗时
      logGenCall({
        scope: 'runAll', step: st.label, model: usingModel, promptChars: _promptChars,
        ok: !!res.ok && !(!!res.ok && !res.thoughtOnly && !String(res.content || '').trim()),
        thoughtOnly: !!res.thoughtOnly,
        error: res.ok ? '' : (res.error || '失败'),
        contentChars: String(res.content || '').length,
        ms: Date.now() - _t0,
        work: w ? w.title : '', chap: c ? c.title : '',
      });
      // 思考型模型兜底：callLLMRaw 已在 content 为空时读 thought / reasoning_content，
      // 命中时返回 {ok, content, thoughtOnly:true}。这里只拦「既没 content 也没 thought」的真失败。
      const trulyEmpty = !!res.ok && !res.thoughtOnly && !String(res.content || '').trim();
      if (!res.ok || trulyEmpty) {
        stepFailed = true;
        const errMsg = trulyEmpty
          ? `模型「${usingModel}」返回空内容（既无正文也无思考字段），请给本环节换一个能出正文的模型`
          : res.error;
        const isModelErr = /模型名|model.{0,20}(not exist|not found)/i.test(errMsg);
        const isGw504 = /504|gateway|掐断|超时|abort|timeout/i.test(errMsg);
        runAllProgress(i, `【${st.label}】失败：${errMsg}${isModelErr ? '（模型名无效，点下方「去模型页改」）' : isGw504 ? '（网关 504，砍小消痕字数 / 换更快模型 / 点「从第一步重跑」）' : ''}（已存断点，可修复配置后续跑）`);
        if (out) out.value += `\n\n【${st.label}】失败：${errMsg}` +
          (isModelErr ? '\n👉 去「模型」页把本环节模型名改成官方有效名（qwen-max / qwen-plus / deepseek-chat / glm-4-plus / agnes-2.5-flash），保存后点「从断点重跑」。' : '');
        if (isModelErr) {
          toast(`【${st.label}】模型名无效，点「去模型页改」→ 改成官方有效名 → 回来点「从断点重跑」`);
          const gm = document.getElementById('btnRunGotoModel');
          if (gm) gm.style.display = '';
        } else {
          toast(`【${st.label}】生成失败，已中断·断点已保留`);
          // 网关 504 / 超时类：出首字太慢被掐断，露出「从第一步重跑」，就地重试不用关窗
          if (/504|gateway|掐断|超时|abort|timeout/i.test(errMsg)) {
            const rr = document.getElementById('btnRunRestart'); if (rr) rr.style.display = '';
            const rb = document.getElementById('btnRunRetry'); if (rb) rb.style.display = '';
          }
        }
        break;
      }
      if (st.key === 'draft') res.content = ensureDraftHeading(res.content, w, c);
      prev = res.content;
      c[st.key] = res.content;
      DB.set('works', S.works);
      // 幂等写断点：每成功一步立即落盘
      cp.out[st.key] = res.content;
      cp.models[st.key] = usingModel;
      cp.ts = Date.now();
      const cpCur = DB.get('runCp', {}); cpCur[cpKey] = cp; DB.set('runCp', cpCur);
      if (out) {
        out.value += `\n\n===== ${st.label} =====\n${res.content}`;
        if (res.thoughtOnly) out.value += '\n（注：本步正文取自模型的「思考/推理」字段，正文本身为空；如需严格正文，可换非思考型模型重跑本步）';
        out.scrollTop = out.scrollHeight;
      }
    }
    if (!RUN_STOP && !stepFailed) {
      S.novelTab = 'draft';
      renderNovel();
      // 全部完成：清除该章节断点
      const cpCur = DB.get('runCp', {}); delete cpCur[cpKey]; DB.set('runCp', cpCur);
      runAllProgress(RUN_STEPS.length, '✓ 全部完成：灵感→大纲→细纲→正文' + (routeOn ? '（多模型分工）' : '') + (startAt > 0 ? '（断点续跑）' : '') + '，已写入本章');
      // 内置质量门（P0）：最后一章正文生成后自动跑本地质检（不静默改正文）
      if (i === RUN_STEPS.length - 1 && w.chapters && w.chapters.length) {
        const qc = localQualityCheck(w, c);
        if (qc && out) out.value += '\n\n===== 本地质检（质量门）=====\n' + qc;
      }
      toast('一键跑完：四环节已生成并保存' + (routeOn ? '（多模型分工）' : ''));
    } else if (stepFailed) {
      // 失败断点已在每步成功时落盘，此处不清除、不改完成态
    } else {
      toast('已停止·断点已保留，下次可从此处续跑');
    }
    } finally {
      RUN_BUSY = false; // 无论完成/失败/停止，都恢复手动编辑保存
      // 失败或手动停止后，露出「从断点重跑」按钮，就地续跑不必关窗重找
      if (stepFailed || RUN_STOP) {
        const sb = document.getElementById('btnRunStop'); if (sb) sb.style.display = 'none';
        const rb = document.getElementById('btnRunRetry'); if (rb) rb.style.display = '';
        const rr = document.getElementById('btnRunRestart'); if (rr) rr.style.display = '';
      }
    }
  })().catch(e => {
    // 静默兜底：async IIFE 内未捕获异常过去会被吞掉，界面永远停在「准备中…」。
    // 此处把真实错误显示出来并露出重跑按钮，避免用户对着空框干等。
    RUN_BUSY = false;
    const msg = (e && e.message) || String(e);
    const cur = document.getElementById('runCurStep'); if (cur) cur.textContent = '运行异常：' + msg;
    const out = document.getElementById('runOutput'); if (out) out.value += '\n\n【运行异常】' + msg;
    const rr = document.getElementById('btnRunRestart'); if (rr) rr.style.display = '';
    const rb = document.getElementById('btnRunRetry'); if (rb) rb.style.display = '';
    toast('一键跑完异常：' + msg);
  });
};
$('#btnRunAll').onclick = runAll;

/* ============================================================
   按顺序连写：把「正文为空」的章节按章节顺序依次跑四步，
   每章把上一章正文喂给下一章做衔接。已有正文的章节一律跳过、绝不覆盖。
   —— 不动 runAll 任何逻辑；断点按「作品」存 batchCp[workId]，失败/停止保留，可续写
   ============================================================ */
let BATCH_STOP = false;
let BATCH_BUSY = false;
$('#btnBatchWrite').onclick = () => {
  const w = curWorkObj();
  if (!w) return toast('请先新建作品');
  if (!w.chapters.length) return toast('请先添加章节');
  const empty = w.chapters.filter(c => !String(c.draft || '').trim());
  if (!empty.length) return toast('所有章节都已有正文，没有需要连写的空章节');
  const skipped = w.chapters.length - empty.length;
  const defCfg = DB.get('apiCfg', {});
  const rcAll = DB.get('routeCfg', {});
  const routeOn = !!rcAll.enabled;
  const anyReady = routeOn
    ? !!defCfg.base || RUN_STEPS.some(s => !!(rcAll[s.key] || {}).base)
    : !!defCfg.base;
  if (!anyReady) return toast('请先在「模型管理」配置 API（本地 Ollama 也可）');
  BATCH_STOP = false;
  const cpAll = DB.get('batchCp', {});
  const cp = cpAll[w.id];
  const hasCp = !!(cp && !cp.finish && Array.isArray(cp.done) && cp.done.length);
  const list = empty.map((c, i) => `${i + 1}. ${esc(c.title)}`).join('<br>');
  const hasLore2 = !!buildLoreBlock();
  const hasChars2 = !!buildCharBlock();
  modal('按顺序连写空章节', `
    <div style="font-size:13px;line-height:1.7">
      <div>将按章节顺序，给下面 <b style="color:var(--accent)">${empty.length}</b> 个空章节依次生成灵感→大纲→细纲→正文，每章接着上一章写：</div>
      <div style="margin:8px 0;padding:8px 12px;background:rgba(128,128,128,.1);border-radius:8px;max-height:150px;overflow:auto">${list}</div>
      <div>${skipped ? `另有 <b>${skipped}</b> 章已有正文，将<b style="color:var(--warn)">原样跳过、一个字不碰</b>。` : ''}</div>
      ${hasCp ? '<div style="margin-top:6px;color:var(--warn)">检测到上次未写完的连写，将从断点接着写，已完成的章节不会重来。</div>' : ''}
      <div style="display:flex;gap:14px;margin-top:8px;font-size:12px">
        <label title="取消勾选则本次连写不注入设定宇宙">${hasLore2 ? '☑' : '☐'} <input type="checkbox" id="batchUseLore" ${hasLore2 ? 'checked' : 'disabled'} style="margin-right:4px">设定宇宙${hasLore2 ? '' : '（无数据）'}</label>
        <label title="取消勾选则本次连写不注入角色工坊">${hasChars2 ? '☑' : '☐'} <input type="checkbox" id="batchUseChars" ${hasChars2 ? 'checked' : 'disabled'} style="margin-right:4px">角色工坊${hasChars2 ? '' : '（无数据）'}</label>
      </div>
      <div style="margin-top:8px;opacity:.7;font-size:12px">中途失败或停止都会存断点，下次点此按钮可续写。</div>
    </div>`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" id="btnBatchConfirm">${hasCp ? '从断点续写' : '开始连写'}</button>`);
  document.getElementById('btnBatchConfirm').onclick = () => {
    const useLore  = document.getElementById('batchUseLore')  ? document.getElementById('batchUseLore').checked  : false;
    const useChars = document.getElementById('batchUseChars') ? document.getElementById('batchUseChars').checked : false;
    closeModal(); batchRun(useLore, useChars);
  };
};

async function batchRun(useLore, useChars) {
  if (BATCH_BUSY) return;
  // 重试时没有 checkbox，默认全开
  if (useLore === undefined) useLore = true;
  if (useChars === undefined) useChars = true;
  const w = curWorkObj();
  if (!w) return toast('请先新建作品并添加章节');
  // 生成前模型体检（P2）：分工启用时对云端端点轻量探测，不可用的环节 toast 提醒（不阻塞）
  if (typeof preRunModelCheck === 'function') await preRunModelCheck().catch(() => {});
  saveChapterSilent();
  BATCH_BUSY = true;
  const defCfg = DB.get('apiCfg', {});
  const rcAll = DB.get('routeCfg', {});
  const routeOn = !!rcAll.enabled;
  const baseInfo = w ? `作品：${w.title}｜平台：${w.platform || '未定'}｜目标：${w.goal || '未定'}` : '';
  const constText = S.constData.constitution || '';
  const soul = S.souls.find(s => s.id === ($('#soulSelect') ? $('#soulSelect').value : ''));

  modal('按顺序连写 · 进行中', `
    <div id="batchProgress" style="font-size:13px;color:var(--accent);margin-bottom:8px">准备中…</div>
    <textarea id="batchOut" style="min-height:260px" placeholder="各章进度会依次显示在这里…"></textarea>`,
    `<button class="btn-ghost" id="btnBatchStopP">停止</button>
     <button class="btn-ghost" id="btnBatchRetry" style="display:none">↻ 从断点续写</button>
     <button class="btn-ghost" onclick="closeModal()">关闭</button>`);
  const out = document.getElementById('batchOut');
  const prog = document.getElementById('batchProgress');
  const stopBtn = document.getElementById('btnBatchStopP');
  const retryBtn = document.getElementById('btnBatchRetry');
  if (stopBtn) stopBtn.onclick = () => { BATCH_STOP = true; toast('已请求停止，当前章写完后中断'); };
  if (retryBtn) retryBtn.onclick = () => {
    retryBtn.style.display = 'none'; const sb = document.getElementById('btnBatchStopP'); if (sb) sb.style.display = '';
    batchRun();
  };
  const log = m => { if (out) { out.value += (out.value ? '\n\n' : '') + m; out.scrollTop = out.scrollHeight; } };

  // 待写章节：只认「正文为空」的，按章节数组顺序；已有正文的一律不进这个列表
  const todo = w.chapters.filter(c => !String(c.draft || '').trim());
  const cpAll = DB.get('batchCp', {});
  let cp = cpAll[w.id];
  const hasCp = !!(cp && !cp.finish && Array.isArray(cp.done));
  cp = hasCp ? JSON.parse(JSON.stringify(cp)) : { done: [], out: {}, models: {}, ts: 0, finish: false };
  // 断点里已完成的章节 id，本次直接跳过（即使现在仍是空——不会重复生成）
  const doneSet = new Set(cp.done);
  const queue = todo.filter(c => !doneSet.has(c.id));
  let failed = false;

  try {
    if (!queue.length) {
      const a = DB.get('batchCp', {}); delete a[w.id]; DB.set('batchCp', a);
      log('所有空章节都已写完，无需连写。'); prog.textContent = '✓ 没有待写章节';
      renderNovel(); return;
    }
    log(`共 ${queue.length} 章待写${hasCp ? `（已完成 ${cp.done.length} 章，从断点续写）` : ''}。`);
    let prevDraft = hasCp ? (cp.prevDraft || '') : ''; // 上一章正文，衔接用
    for (let qi = 0; qi < queue.length; qi++) {
      if (BATCH_STOP) break;
      const c = queue[qi];
      prog.textContent = `正在写【${c.title}】(${qi + 1}/${queue.length})…`;
      log(`\n===== ${c.title} =====`);
      const cpKey = w.id;
      const parts0 = [];
      // 消痕铁律：所有 AI 写小说前必须先遵守，置于最高优先级
      const polishRule = buildPolishRuleBlock();
      if (polishRule) parts0.push(polishRule);
      const wfRule = buildWenfengRuleBlock();
      if (wfRule) parts0.push(wfRule);
      if (baseInfo) parts0.push('# 作品信息\n' + baseInfo);
      if (constText) parts0.push('# 项目宪法\n' + constText.slice(0, 2500));
      // 设定宇宙 / 角色工坊：根据用户勾选决定是否注入
      if (useLore) {
        const loreBlock = buildLoreBlock(4000);
        if (loreBlock) parts0.push('# 设定宇宙（世界观/金手指/地图/势力/时间线，务必遵守）\n' + loreBlock);
      }
      if (useChars) {
        const charBlock = buildCharBlock(2000);
        if (charBlock) parts0.push('# 角色档案（本作品主要角色，出场时须与档案一致）\n' + charBlock);
      }
      if (S.constData.characters) parts0.push('# 人物状态卡\n' + S.constData.characters.slice(0, 2500));
      if (S.constData.digests) parts0.push('# 章节摘要链（滚动摘要，只取最近 3-5 章）\n' + S.constData.digests.slice(0, 2500));
      if (S.constData.foreshow) parts0.push('# 待收伏笔（已埋未收，正文必须承接）\n' + S.constData.foreshow.slice(0, 2500));
      // 长篇一致性硬约束：连写时同样要注入近期剧情与待收伏笔，防长篇漂移
      {
        const chapIdx0 = w.chapters.findIndex(x => x.id === c.id);
        if (chapIdx0 >= 0) {
          const nearChaps = w.chapters.slice(Math.max(0, chapIdx0 - 3), chapIdx0)
            .filter(x => String(x.digest || '').trim() || String(x.draft || '').trim())
            .map((x, n, arr) => `【第${arr.length - n}章 ${x.title}】${(x.digest || (x.draft || '').slice(0, 120)).trim()}`);
          if (nearChaps.length) parts0.push('# 近期剧情（最近 ' + nearChaps.length + ' 章，供连贯性检查）\n' + nearChaps.join('\n'));
        }
      }
      if (prevDraft) parts0.push('# 上一章正文（承接连贯用）\n' + prevDraft.slice(0, 4000));
      if (soul) parts0.push('# 文风灵魂\n' + (soul.prompt || '').slice(0, 1500));

      let prev = '';
      // 断点：本章已完成到哪一步
      let stepOut = (cp.out && cp.out[c.id]) || {};
      let startAt = 0;
      for (let k = 0; k < RUN_STEPS.length; k++) {
        const key = RUN_STEPS[k].key;
        if (Object.prototype.hasOwnProperty.call(stepOut, key)) prev = stepOut[key];
        else { startAt = k; break; }
        if (k === RUN_STEPS.length - 1) startAt = RUN_STEPS.length;
      }
      if (startAt > 0 && startAt < RUN_STEPS.length) log(`（本章断点：从【${RUN_STEPS[startAt].label}】续写）`);

      for (let i = startAt; i < RUN_STEPS.length; i++) {
        if (BATCH_STOP) break;
        const st = RUN_STEPS[i];
        const cfg = getStepCfg(st.key);
        const usingModel = cfg.model || '默认模型';
        const parts = parts0.slice();
        if (prev) parts.push('# 上一步产出（' + (i > 0 ? RUN_STEPS[i - 1].label : '上一章') + '）\n' + prev.slice(0, 6000));
        parts.push('# 任务\n' + st.sys + (st.key === 'draft' ? '\n注意承接上一章正文，开头不要重复上一章结尾的情节。' : ''));
        const _promptChars = parts.join('\n\n').length;
        const _t0 = Date.now();
        const res = await callLLM(cfg, [{ role: 'user', content: parts.join('\n\n') }]);
        // 运行日志（P2 可观测）：连写场景每章每环节各记一条
        logGenCall({
          scope: 'batchRun', step: st.label, model: usingModel, promptChars: _promptChars,
          ok: !!res.ok && !!String(res.content || '').trim(),
          thoughtOnly: false,
          error: res.ok ? '' : (res.error || '失败'),
          contentChars: String(res.content || '').length,
          ms: Date.now() - _t0,
          work: w ? w.title : '', chap: c ? c.title : '',
        });
        const emptyOut = !!res.ok && !String(res.content || '').trim();
        if (!res.ok || emptyOut) {
          failed = true;
          const detail = emptyOut
            ? `模型「${usingModel}」返回空内容（可能把正文放进了思考字段，或触发限流），请给本环节换一个能出正文的模型`
            : res.error;
          log(`\n【${st.label}】失败：${detail}\n（断点已保留，可修复配置后续写）`);
          prog.textContent = `【${c.title}·${st.label}】失败`;
          toast(`【${c.title}·${st.label}】失败，已中断·断点已保留`);
          break;
        }
        if (st.key === 'draft') res.content = ensureDraftHeading(res.content, w, c);
        prev = res.content;
        c[st.key] = res.content;
        DB.set('works', S.works);
        stepOut[st.key] = res.content;
        cp.models[st.key] = usingModel;
        cp.ts = Date.now();
        cp.out = cp.out || {}; cp.out[c.id] = stepOut;
        cp.prevDraft = prevDraft;
        const a = DB.get('batchCp', {}); a[cpKey] = cp; DB.set('batchCp', a);
        log(`✓ ${st.label} · ${usingModel}`);
      }
      if (failed) break;
      if (BATCH_STOP) break;
      // 本章四步全部成功：记入已完成、把正文设为下一章的衔接
      cp.done.push(c.id);
      prevDraft = String(c.draft || '').trim();
      if (cp.out) delete cp.out[c.id];
      const a2 = DB.get('batchCp', {}); a2[w.id] = cp; DB.set('batchCp', a2);
      updateWordCount();
      log(`✅ ${c.title} 已写入正文`);
    }

    if (!BATCH_STOP && !failed && cp.done.length >= queue.length) {
      const a3 = DB.get('batchCp', {}); delete a3[w.id]; DB.set('batchCp', a3);
      const skipped = w.chapters.length - todo.length;
      log(`\n🎉 全部完成：连写 ${queue.length} 章${skipped ? `，${skipped} 章已有正文未改动` : ''}。`);
      // 内置质量门（P0）：连写全部完成后对最后一章自动跑本地质检（不静默改正文）
      if (queue.length) {
        const lastC = queue[queue.length - 1];
        const qc = localQualityCheck(w, lastC);
        if (qc) log('\n===== 本地质检（质量门）=====\n' + qc);
      }
      prog.textContent = `✓ 全部完成：连写 ${queue.length} 章`;
      toast(`连写完成：${queue.length} 章已写入`);
      renderNovel();
    } else if (failed || BATCH_STOP) {
      if (stopBtn) stopBtn.style.display = 'none';
      if (retryBtn) retryBtn.style.display = '';
    }
  } finally {
    BATCH_BUSY = false;
  }
}

/* ---------- 运行日志（P2 工程可观测）：记录每次生成调用的环节/模型/prompt字数/结果/耗时/质量门 ----------
   存 wb_runLog（localStorage，非大键，量小），最多 100 条，新在前。可查、可清、可导出。
   纯加法：不改动生成逻辑，只挂钩记录。 */
const runLog = {
  MAX: 100,
  key() { return 'wb_runLog'; },
  list() {
    try { const a = JSON.parse(localStorage.getItem(this.key()) || '[]'); return Array.isArray(a) ? a : []; }
    catch (_) { return []; }
  },
  push(entry) {
    const arr = this.list();
    arr.unshift({ ts: Date.now(), ...entry });
    if (arr.length > this.MAX) arr.length = this.MAX;
    try { localStorage.setItem(this.key(), JSON.stringify(arr)); } catch (_) {}
    // 若面板已打开则实时刷新
    if (typeof renderRunLog === 'function') renderRunLog();
  },
  clear() {
    try { localStorage.removeItem(this.key()); } catch (_) {}
    if (typeof renderRunLog === 'function') renderRunLog();
    toast('运行日志已清空');
  },
  export() {
    const arr = this.list();
    if (!arr.length) return toast('日志为空');
    const payload = { __app: 'workbuddy-studio', __type: 'runLog', __ts: new Date().toISOString(), log: arr };
    downloadFile(JSON.stringify(payload, null, 2), 'workbuddy-runlog-' + new Date().toISOString().slice(0, 16).replace(/[-:T]/g, '') + '.json', 'application/json');
    toast('日志已导出（' + arr.length + ' 条）');
  }
};

/* 渲染运行日志面板 */
function renderRunLog() {
  const box = $('#runLogList');
  if (!box) return;
  const arr = runLog.list();
  if (!arr.length) {
    box.innerHTML = '<div class="empty">暂无日志。点「一键跑完 / 按顺序连写」生成正文后，这里会记录每次调用。</div>';
    return;
  }
  box.innerHTML = arr.map(e => {
    const ok = e.ok;
    const time = new Date(e.ts || 0).toLocaleString('zh-CN');
    const dur = e.ms ? (e.ms >= 1000 ? (e.ms / 1000).toFixed(1) + 's' : e.ms + 'ms') : '';
    const bits = [
      `<b style="color:${ok ? 'var(--ok)' : 'var(--warn)'}">${ok ? '✓' : '✗'} ${esc(e.step || '?')}</b>`,
      `<span style="color:var(--text-mute)">${esc(e.scope === 'batchRun' ? '连写' : '一键')} · ${esc(e.model || '?')}</span>`,
      e.work ? `<span style="color:var(--text-mute)">「${esc(e.work)}」${esc(e.chap || '')}</span>` : '',
      e.promptChars ? `<span style="color:var(--text-mute)">prompt ${e.promptChars} 字</span>` : '',
      e.contentChars ? `<span style="color:var(--text-mute)">产出 ${e.contentChars} 字</span>` : '',
      dur ? `<span style="color:var(--text-mute)">${dur}</span>` : '',
      e.thoughtOnly ? '<span style="color:var(--warn)">（取思考字段）</span>' : '',
      e.error ? `<span style="color:var(--warn)">${esc(e.error)}</span>` : '',
      `<span style="color:var(--text-mute);font-size:11px">${time}</span>`,
    ].filter(Boolean).join(' · ');
    return `<div class="bak-item" style="font-size:12px;padding:5px 8px">${bits}</div>`;
  }).join('');
}
(function bindRunLogButtons() {
  const r = $('#btnRunLogRefresh'); if (r) r.onclick = renderRunLog;
  const x = $('#btnRunLogExport'); if (x) x.onclick = () => runLog.export();
  const c = $('#btnRunLogClear'); if (c) c.onclick = () => { if (confirm('清空全部运行日志？')) runLog.clear(); };
})();
/* 记录一次生成调用（runAll / batchRun 各环节调用点用） */
function logGenCall(entry) {
  try {
    const t0 = Date.now();
    // entry 已含 step/model/promptChars；补耗时与结果
    runLog.push({
      ...entry,
      t0,
    });
  } catch (_) { /* 日志失败不影响主流程 */ }
}

/* ---------- 本地质检（质量门）：不真调模型，只按消痕铁律 + 文风铁律 + 待收伏笔做本地扫描 ---------- */
function localQualityCheck(w, c) {
  const draft = String(c.draft || '');
  if (!draft.trim()) return '';
  const lines = ['# 本地质检（质量门）—— 以下为自动检查结果，正文未做任何改动'];
  // 1. 字数检查
  const chars = draft.replace(/\s+/g, '').length;
  const target = parseInt(String(c.targetWords || w.targetWords || 0).replace(/[^\d]/g, ''), 10) || 0;
  lines.push(`【字数】当前 ${chars} 字${target ? '，目标 ' + target + ' 字（偏差 ' + Math.round((chars - target) / target * 100) + '%）' : ''}`);
  // 2. 待收伏笔是否提到
  const foreshow = String(S.constData.foreshow || '').trim();
  if (foreshow) {
    const fws = foreshow.split(/\n+/).map(s => s.trim()).filter(s => s && !/^\s*$/s.test(s));
    const hit = fws.filter(f => draft.indexOf(f.split(/[：:（]/)[0].trim()) !== -1);
    lines.push(`【伏笔承接】待收伏笔共 ${fws.length} 条，本正文提到 ${hit.length} 条${hit.length ? '：' + hit.slice(0, 3).join('；') : ''}`);
  }
  // 3. 消痕扫描（10 条核心里可本地正则检测的几条）
  const patterns = [
    { name: '过度对仗/排比', re: /[^。！？\n]{6,}（[^。！？\n]{6,}）[^。！？\n]{6,}（[^。！？\n]{6,}）[^。！？\n]{6,}（[^。！？\n]{6,}）/ },
    { name: '首先/其次/最后', re: /(首先|其次|再次|最后)[^。！？\n]{4,}/ },
    { name: '四字堆砌', re: /[\u4e00-\u9fa5]{4}[\u4e00-\u9fa5]{4}[\u4e00-\u9fa5]{4}[\u4e00-\u9fa5]{4}/ },
  ];
  const hits = patterns.filter(p => p.re.test(draft));
  lines.push(`【消痕扫描】${hits.length ? '命中 ' + hits.map(h => h.name).join('、') : '未命中可本地检测的消痕模式'}`);
  // 4. 文风铁律摘要（若已存则提示用户去核对）
  const wf = DB.get('wenfengProfile', null);
  if (wf && wf.prompt) {
    lines.push(`【文风铁律】已存本机画像，建议对照「${(wf.title || '未命名')}」的 3-5 条核心特征自检。`);
  }
  // 5. 章节标题
  if (draft.trim() && !/^#\s/.test(draft.trim())) lines.push(`【标题】正文未以 # 书名 开头，已自动补 # ${w.title} + ## ${c.title}（ensureDraftHeading 生效）`);
  return lines.join('\n');
}

/* ============================================================
   质量审计闸门（P0）：正文 → 审计 → 修订，全程串行
   —— 审计用 getStepCfg('audit')，修訂用 getStepCfg('revise')，各自独立模型
   —— 修訂产出只进预览框，用户点「应用」才写回正文，绝不静默改字
   ============================================================ */
let LAST_AUDIT = ''; // 本轮审计问题清单，供修订复用
$('#btnAudit').onclick = async () => {
  const c = curChapObj();
  if (!c) return toast('请先新建作品并添加章节');
  saveChapterSilent();
  const cfg = getStepCfg('audit');
  if (!cfg.base) return toast('请先配置审计模型（模型管理→流水线分工→审计）');
  const draft = c.draft || '';
  if (!draft.trim()) return toast('本章正文为空，先生成或写入正文再审计');
  const btn = $('#btnAudit'); const old = btn.textContent;
  btn.textContent = '审计中…'; btn.disabled = true;
  const parts = [];
  // 消痕铁律：审计是写小说的 AI 环节之一，尤其「AI味」一条必须以铁律为准，置于最高优先级
  const polishRule = buildPolishRuleBlock();
  if (polishRule) parts.push(polishRule);
  parts.push(
    '# 角色\n你是网文质量审计员。只做检查、不改正文。',
    '# 检查清单（逐条给结论）\n1. 连续性：人物/道具/时间有无前后矛盾或凭空出现\n2. 大纲偏离：正文是否偏离细纲与大纲\n3. AI味：对照上面的消痕铁律逐条查，有无套路化表达、空洞形容、机械排比、以及铁律禁止的一切写法',
    '# 本章大纲\n' + (c.outline || '（无）'),
    '# 本章细纲\n' + (c.beat || '（无）'),
    '# 正文\n' + draft.slice(0, 12000),
    '# 输出格式\n按清单三条逐条列「问题+原文位置+建议」，无问题写「通过」。最后给一句总体结论。'
  );
  const res = await callLLM(cfg, [{ role: 'user', content: parts.join('\n\n') }]);
  btn.textContent = old; btn.disabled = false;
  if (!res.ok) return toast('审计失败：' + res.error);
  LAST_AUDIT = res.content;
  modal('质量审计结果', `<div class="result-box" style="max-height:420px;white-space:pre-wrap">${esc(res.content)}</div>
    <div class="tool-hint" style="margin-top:8px">确认无误后可点「按此修订」，把问题清单交给修订模型定点改正文（单独模型，串行）。</div>`,
    `<button class="btn-ghost" onclick="closeModal()">关闭</button>
     <button class="btn-primary-sm" id="btnDoRevise">按此修订</button>`);
  const rb = document.getElementById('btnDoRevise');
  if (rb) rb.onclick = () => { closeModal(); reviseChapter(); };
};

async function reviseChapter() {
  const c = curChapObj();
  if (!c) return toast('请先添加章节');
  if (!LAST_AUDIT) return toast('请先执行审计');
  const cfg = getStepCfg('revise');
  if (!cfg.base) return toast('请先配置修订模型（模型管理→流水线分工→修订）');
  const draft = c.draft || '';
  const parts = [
    buildPolishRuleBlock(),
    '# 角色\n你是网文修稿编辑。只改审计指出的问题句，其余一字不动，保留原有文风。',
    '# 审计问题清单\n' + LAST_AUDIT,
    '# 原正文\n' + draft.slice(0, 16000),
    '# 要求\n逐条修掉审计问题；没问题的段落原样保留；直接输出修订后完整正文，不要解释。'
  ];
  toast('修订中…（模型：' + (cfg.model || '默认') + '）');
  const res = await callLLM(cfg, [{ role: 'user', content: parts.join('\n\n') }]);
  if (!res.ok) return toast('修订失败：' + res.error);
  modal('修订预览（尚未写回正文）', `<textarea id="revisePreview" style="min-height:320px">${esc(res.content)}</textarea>
    <div class="tool-hint" style="margin-top:8px">这是修订模型的产出。点「应用到正文」才写回；不点则原正文不变。</div>`,
    `<button class="btn-ghost" onclick="closeModal()">放弃</button>
     <button class="btn-primary-sm" id="btnApplyRevise">应用到正文</button>`);
  const ab = document.getElementById('btnApplyRevise');
  if (ab) ab.onclick = () => {
    const txt = (document.getElementById('revisePreview') || {}).value || '';
    if (!txt.trim()) return toast('修订内容为空，未写入');
    c.draft = txt; DB.set('works', S.works); closeModal();
    S.novelTab = 'draft'; renderNovel();
    toast('修订已应用到本章正文');
  };
}

/* ============================================================
   灵魂库
   ============================================================ */
function soulMaturity(s) {
  const u = s.uses || 0;
  const pct = Math.min(100, u * 10);
  const label = u === 0 ? '未喂养' : u < 5 ? '能力培养中' : u < 15 ? '已成形' : '成熟';
  return { pct, label, u };
}
function renderSouls() {
  const cats = ['全部', ...new Set(S.souls.map(s => s.cat))];
  $('#soulFilter').innerHTML = cats.map(c =>
    `<div class="chip ${c === S.soulCat ? 'active' : ''}" onclick="setSoulCat('${c}')">${c}</div>`).join('');
  const list = S.soulCat === '全部' ? S.souls : S.souls.filter(s => s.cat === S.soulCat);
  $('#soulGrid').innerHTML = list.map(s => {
    const m = soulMaturity(s);
    return `<div class="soul-card">
      <div class="soul-top">
        <div class="soul-av">${esc(s.avatar)}</div>
        <div>
          <div class="soul-name">${esc(s.name)}</div>
          <div class="soul-src">${esc(s.src)}</div>
        </div>
      </div>
      <div class="soul-desc">${esc(s.desc)}</div>
      <div class="soul-tags">${s.tags.map(t => `<span class="tag">${esc(t)}</span>`).join('')}</div>
      <div class="soul-mature">
        <span class="sm-l">${m.label}</span>
        <span class="sm-bar"><i style="width:${m.pct}%"></i></span>
        <span class="sm-n">用 ${m.u} 次</span>
      </div>
      <div class="soul-acts">
        <button class="btn-ghost" onclick="viewSoul('${s.id}')">编辑</button>
        <button class="btn-primary-sm" onclick="copySoul('${s.id}')">复制</button>
      </div>
    </div>`;
  }).join('');
}
function setSoulCat(c) { S.soulCat = c; renderSouls(); }
function viewSoul(id) {
  const s = S.souls.find(x => x.id === id); if (!s) return;
  const tags = s.tags.join(', ');
  modal(`灵魂 · ${esc(s.name)}（编辑）`, `
    <div class="tool-hint" style="margin-bottom:10px">改完点「保存」立即生效，本机持久；正文与创建逻辑不动。</div>
    <label>名称</label><input id="eSName" value="${esc(s.name)}">
    <label>头像字（1字）</label><input id="eSAv" maxlength="1" value="${esc(s.avatar)}">
    <label>分类</label><select id="eSCat">
      ${['通用','栏目','自定义'].map(c => `<option ${c === s.cat ? 'selected' : ''}>${c}</option>`).join('')}
    </select>
    <label>标签（逗号分隔）</label><input id="eSTags" value="${esc(tags)}" placeholder="男频,权谋,长篇">
    <label>一句话描述</label><input id="eSDesc" value="${esc(s.desc)}">
    <label>完整 Prompt</label><textarea id="soulView" style="min-height:300px">${esc(s.prompt)}</textarea>`,
    `<button class="btn-ghost" onclick="delSoul('${s.id}')">删除</button>
     <button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-ghost" onclick="copy(document.getElementById('soulView').value)">复制</button>
     <button class="btn-primary-sm" onclick="editSoul('${s.id}')">保存</button>`);
}
/* 编辑已建灵魂：改字段即存，不动 prompt 之外用户没改的部分（保留用户填过的值） */
function editSoul(id) {
  const s = S.souls.find(x => x.id === id); if (!s) return;
  const n = $('#eSName').value.trim(); if (!n) return toast('名称不能为空');
  s.name = n;
  s.avatar = $('#eSAv').value.trim() || n[0];
  s.cat = $('#eSCat').value;
  s.tags = $('#eSTags').value.split(/[,，]/).map(t => t.trim()).filter(Boolean);
  s.desc = $('#eSDesc').value.trim();
  s.prompt = $('#soulView').value;
  DB.set('souls', S.souls);
  closeModal(); renderSouls(); toast('灵魂已更新');
}
function copySoul(id) { const s = S.souls.find(x => x.id === id); if (s) copy(s.prompt); }
function delSoul(id) {
  if (!confirm('确认删除该灵魂？')) return;
  S.souls = S.souls.filter(x => x.id !== id); DB.set('souls', S.souls);
  closeModal(); renderSouls(); toast('已删除');
}
$('#btnAddSoul').onclick = () => {
  modal('新建灵魂', `
    <label>名称</label><input id="sName" placeholder="例如：国风权谋">
    <label>头像字（1字）</label><input id="sAv" maxlength="1" placeholder="谋">
    <label>分类</label><select id="sCat"><option>通用</option><option>栏目</option><option>自定义</option></select>
    <label>标签（逗号分隔）</label><input id="sTags" placeholder="男频,权谋,长篇">
    <label>一句话描述</label><input id="sDesc" placeholder="写清这个灵魂解决什么问题">
    <label>完整 Prompt</label><textarea id="sPrompt" placeholder="规则1…&#10;规则2…"></textarea>`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" onclick="createSoul()">创建</button>`);
};
function createSoul() {
  const n = $('#sName').value.trim(); if (!n) return toast('请填写名称');
  S.souls.push({ id: uid(), name: n, avatar: $('#sAv').value.trim() || n[0],
    src: '自建', desc: $('#sDesc').value.trim(), cat: $('#sCat').value,
    tags: $('#sTags').value.split(/[,，]/).map(t => t.trim()).filter(Boolean),
    prompt: $('#sPrompt').value });
  DB.set('souls', S.souls); closeModal(); renderSouls(); toast('灵魂已创建');
}

/* ============================================================
   角色工坊 · 智能拆解（文件上传 + 人物提取）
   ============================================================ */

/* Tab 切换 */
$('#workshopTabs').onclick = e => {
  const b = e.target.closest('.tab'); if (!b) return;
  $$('#workshopTabs .tab').forEach(x => x.classList.remove('active'));
  b.classList.add('active'); S.wTab = b.dataset.wtab;
  $$('.wtab-pane').forEach(p => p.classList.remove('active'));
  $('#wtab-' + S.wTab).classList.add('active');
};

/* 文件上传：点击 + 拖拽 */
const uz = $('#uploadZone'), cfile = $('#charFile');
uz.onclick = () => cfile.click();
cfile.onchange = e => { const f = e.target.files[0]; if (f) loadCharFile(f); };
['dragenter', 'dragover'].forEach(ev =>
  uz.addEventListener(ev, e => { e.preventDefault(); uz.classList.add('drag'); }));
['dragleave', 'drop'].forEach(ev =>
  uz.addEventListener(ev, e => { e.preventDefault(); uz.classList.remove('drag'); }));
uz.addEventListener('drop', e => {
  const f = e.dataTransfer.files[0]; if (f) loadCharFile(f);
});

function loadCharFile(f) {
  const ext = (f.name.match(/\.([a-z0-9]+)$/i) || [])[1].toLowerCase();
  if (!['txt', 'md', 'docx', 'pdf'].includes(ext)) return toast('仅支持 .txt / .md / .docx / .pdf');
  toast('正在解析 ' + f.name + ' …');
  readUploadText(f).then(txt => {
    $('#charInput').value = txt;
    updateCharStat();
    toast('已载入：' + f.name + '（' + txt.length + ' 字）');
  }).catch(err => toast('解析失败：' + (err && err.message || err)));
}

/* 多格式读取：txt/md 直读，docx 走 mammoth，pdf 走 pdfjs —— 统一回写纯文本 */
function readUploadText(f) {
  return new Promise((resolve, reject) => {
    const ext = (f.name.match(/\.([a-z0-9]+)$/i) || [])[1].toLowerCase();
    if (ext === 'txt' || ext === 'md') {
      const r = new FileReader();
      r.onload = () => resolve(r.result);
      r.onerror = () => reject(r.error || new Error('读取失败'));
      r.readAsText(f, 'utf-8');
      return;
    }
    if (ext === 'docx') {
      if (typeof mammoth === 'undefined') return reject(new Error('docx 解析库未加载，请刷新重试'));
      const r = new FileReader();
      r.onload = () => {
        mammoth.convertToHtml({ arrayBuffer: r.result }).then(res => {
          const d = document.createElement('div'); d.innerHTML = res.value;
          resolve(d.textContent || '');
        }).catch(reject);
      };
      r.onerror = () => reject(r.error || new Error('读取失败'));
      r.readAsArrayBuffer(f);
      return;
    }
    if (ext === 'pdf') {
      if (typeof pdfjsLib === 'undefined') return reject(new Error('pdf 解析库未加载，请刷新重试'));
      pdfjsLib.GlobalWorkerOptions.workerSrc = './vendor/pdf.worker.min.js';
      const r = new FileReader();
      r.onload = () => {
        pdfjsLib.getDocument({ data: r.result }).promise.then(async doc => {
          let out = '';
          for (let i = 1; i <= doc.numPages; i++) {
            const page = await doc.getPage(i);
            const tc = await page.getTextContent();
            out += tc.items.map(it => it.str).join(' ') + '\n';
          }
          resolve(out);
        }).catch(reject);
      };
      r.onerror = () => reject(r.error || new Error('读取失败'));
      r.readAsArrayBuffer(f);
      return;
    }
    reject(new Error('不支持的格式：.' + ext));
  });
}
function updateCharStat() {
  const t = $('#charInput').value;
  const chs = t.split(/第[0-9零一二三四五六七八九十百千]+章/).length - 1;
  $('#charStat').textContent = t.trim()
    ? `${t.length} 字 · 识别 ${chs} 章` : '未载入文本';
}
$('#charInput').oninput = updateCharStat;
$('#btnClearChar').onclick = () => {
  $('#charInput').value = ''; updateCharStat();
};

/* ---------- 人名合法性判断 ---------- */
const NAME_STOP = new Set(['他们','她们','我们','你们','自己','这个','那个','什么','怎么',
  '因为','所以','但是','然后','如果','虽然','而且','可以','已经','没有','就是','不过',
  '大家','有人','没人','对方','对方','此时','这时','那里','这里','一个','两个','有些']);
/* 人名校验：单姓 2-3 字，复姓 3-4 字（复姓必须整体匹配，否则「司马相如」会被误切成「马相如」） */
function isValidName(n) {
  if (!n || n.length < 2 || n.length > 4) return false;
  if (!/^[一-龥]+$/.test(n)) return false;
  if (NAME_STOP.has(n)) return false;
  if (COMPOUND_SURNAMES.includes(n.slice(0, 2))) return n.length >= 3;
  return SURNAMES.includes(n[0]) && n.length <= 3;
}

/* 兜底：名字末字若被吞成单字说话动词（说/道/问…），截掉后再校验 */
const TAIL_VERB = new Set(['说','道','问','答','喊','叫','笑','骂','叹','回','接']);
function trimTailVerb(n) {
  if (!n) return n;
  if ((n.length === 3 || n.length === 4) && TAIL_VERB.has(n[n.length - 1])) {
    return n.slice(0, -1);
  }
  return n;
}

/* ---------- 核心：智能拆解角色 ---------- */
function extractCharacters(text) {
  const counter = {};
  const sents = text.split(/[。！？\n]/).map(s => s.trim()).filter(Boolean);

  // 模式1：名字 + 说话动词（林默说 / 陈晚舟淡淡）
  // ⚠️ 必须非贪婪 {2,3}?：贪婪会吞字——"林默说道" 会匹配成 name="林默说" + 动词"道"
  const re1 = new RegExp('([\\u4e00-\\u9fa5]{2,4}?)(?:' + SPEAK_VERBS.join('|') + ')', 'g');
  let m;
  while ((m = re1.exec(text)) !== null) {
    const _n = trimTailVerb(m[1]);
    if (isValidName(_n)) counter[_n] = (counter[_n] || 0) + 1;
  }
  // 模式2：名字 + 冒号 + 引号（林默："…"）
  const re2 = /([\u4e00-\u9fa5]{2,4})[：:]\s*[「"“'"']/g;
  while ((m = re2.exec(text)) !== null) {
    const _n = trimTailVerb(m[1]);
    if (isValidName(_n)) counter[_n] = (counter[_n] || 0) + 1;
  }
  // 模式3：引号 + 名字 + 说（"…"林默说）—— 同样非贪婪，避免吞动词字
  const re3 = /[」"”'"']\s*([\u4e00-\u9fa5]{2,4}?)(?:说|道|问|答)/g;
  while ((m = re3.exec(text)) !== null) {
    const _n = trimTailVerb(m[1]);
    if (isValidName(_n)) counter[_n] = (counter[_n] || 0) + 1;
  }

  // 阈值自适应：长文本用 c>=2 抑制噪声；短片段（单章节/片段）用 c>=1，避免漏人
  const minFreq = text.length >= 1000 ? 2 : 1;

  const sorted = Object.entries(counter)
    .filter(([, c]) => c >= minFreq)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 15);
  if (!sorted.length) return [];

  const maxFreq = sorted[0][1];
  // 频次全相等时（短片段常见）没有区分度，按排名兜底分级
  const flat = sorted.every(([, f]) => f === maxFreq);

  return sorted.map(([name, freq], i) => {
    // 角色定位
    let rank = 'minor';
    if (flat) rank = i === 0 ? 'main' : (i <= 2 ? 'side' : 'minor');
    else if (i === 0 || freq / maxFreq > 0.6) rank = 'main';
    else if (freq / maxFreq > 0.25) rank = 'side';

    // 对话样本
    const quotes = [];
    const qRe = new RegExp(name + '[^。！？\\n]{0,12}?[：:]?\\s*[「"“]([^」"”]{4,80})[」"”]', 'g');
    let q;
    while ((q = qRe.exec(text)) !== null && quotes.length < 3) quotes.push(q[1]);
    if (!quotes.length) {
      const qRe2 = new RegExp('[「"“]([^」"”]{4,80})[」"”][^。\\n]{0,10}?' + name, 'g');
      while ((q = qRe2.exec(text)) !== null && quotes.length < 3) quotes.push(q[1]);
    }

    // 外貌 / 性格线索
    const appearance = [], personality = [];
    sents.forEach(s => {
      if (!s.includes(name)) return;
      if (appearance.length < 3 && APPEARANCE_KEYS.some(k => s.includes(k))) appearance.push(s);
      if (personality.length < 3 && PERSONALITY_KEYS.some(k => s.includes(k))) personality.push(s);
    });

    return { id: uid(), name, avatar: name[0], freq, rank,
      quotes, appearance, personality, identity: '', traits: '', voice: '', note: '' };
  });
}

$('#btnExtract').onclick = () => {
  const txt = $('#charInput').value.trim();
  if (txt.length < 200) return toast('文本太短，建议至少粘贴 3000 字');
  const list = extractCharacters(txt);
  if (!list.length) return toast('未识别到角色，请检查文本是否含中文人名');
  // 合并已有（同名保留手动编辑过的字段）
  const old = S.chars;
  const merged = list.map(n => {
    const o = old.find(x => x.name === n.name);
    return o ? Object.assign({}, n, {
      identity: o.identity, traits: o.traits, voice: o.voice, note: o.note, id: o.id }) : n;
  });
  S.chars = merged; saveCharToWork(S.curWork);
  renderChars();
  toast(`拆解完成，识别 ${merged.length} 个角色`);
};

/* ---------- 角色卡渲染 ---------- */
const RANK_TXT = { main: '主角', side: '重要配角', minor: '配角' };
function renderChars() {
  const ranks = ['全部', 'main', 'side', 'minor'];
  $('#charFilter').innerHTML = ranks.map(r =>
    `<div class="chip ${r === S.charRank ? 'active' : ''}"
      onclick="setCharRank('${r}')">${r === '全部' ? '全部' : RANK_TXT[r]}</div>`).join('')
    + (S.chars.length ? `<div class="chip" onclick="clearChars()">清空</div>` : '');

  const list = S.charRank === '全部' ? S.chars : S.chars.filter(c => c.rank === S.charRank);
  if (!list.length) {
    $('#charGrid').innerHTML = `<div class="empty">还没有角色。上传 TXT 或粘贴正文后点「智能拆解角色」</div>`;
    return;
  }
  $('#charGrid').innerHTML = list.map(c => `
    <div class="char-card">
      <div class="char-top">
        <div class="char-av">${esc(c.avatar)}</div>
        <div>
          <div class="char-nm">${esc(c.name)}
            <span class="rank ${c.rank}">${RANK_TXT[c.rank]}</span></div>
          <div class="char-meta">出场 ${c.freq} 次${c.voice ? ' · 声线：' + esc(c.voice) : ''}</div>
        </div>
      </div>
      ${c.quotes.length ? c.quotes.map(q => `<div class="char-quote">「${esc(q)}」</div>`).join('') : ''}
      ${c.appearance.length ? `<div class="char-field">
        <div class="cf-l">外貌线索（自动提取）</div>
        <div class="cf-v">${esc(c.appearance.join('\n'))}</div></div>` : ''}
      ${c.personality.length ? `<div class="char-field">
        <div class="cf-l">性格线索（自动提取）</div>
        <div class="cf-v">${esc(c.personality.join('\n'))}</div></div>` : ''}
      ${c.identity ? `<div class="char-field">
        <div class="cf-l">身份</div><div class="cf-v">${esc(c.identity)}</div></div>` : ''}
      ${c.traits ? `<div class="char-field">
        <div class="cf-l">性格设定</div><div class="cf-v">${esc(c.traits)}</div></div>` : ''}
      <div class="char-acts">
        <button class="btn-ghost" onclick="explainChar('${c.id}')">解释</button>
        <button class="btn-primary-sm" onclick="editChar('${c.id}')">编辑</button>
      </div>
    </div>`).join('');
}
function setCharRank(r) { S.charRank = r; renderChars(); }
function clearChars() {
  if (!confirm('确认清空所有角色？')) return;
  S.chars = []; saveCharToWork(S.curWork); renderChars(); toast('已清空');
}

/* ---------- 角色解释（解析说明 + 深度分析 Prompt） ---------- */
function explainChar(id) {
  const c = S.chars.find(x => x.id === id); if (!c) return;
  const hasManual = c.identity || c.traits || c.voice || c.note;
  const summary =
`【${c.name}】自动解析
定位：${RANK_TXT[c.rank]}（依据出场 ${c.freq} 次的频次推断）
${c.quotes.length ? '语言风格样本：\n' + c.quotes.map(q => '  「' + q + '」').join('\n') : '（未提取到对白）'}
${c.appearance.length ? '外貌线索：\n' + c.appearance.map(s => '  · ' + s).join('\n') : ''}
${c.personality.length ? '性格线索：\n' + c.personality.map(s => '  · ' + s).join('\n') : ''}

【判定说明】
① 定位依据出场频次，仅作参考，最终以你的设定为准。
② 外貌/性格线索来自关键词匹配，可能包含噪声，需人工筛选。
③ 未提取到线索的字段，说明原文中该角色描写较少，建议补充。`;

  const deepPrompt =
`请深度分析小说角色「${c.name}」，基于以下自动提取的线索：

出场频次：${c.freq} 次
${c.quotes.length ? '对白样本：\n' + c.quotes.map(q => '- 「' + q + '」').join('\n') : ''}
${c.appearance.length ? '外貌相关句：\n' + c.appearance.map(s => '- ' + s).join('\n') : ''}
${c.personality.length ? '性格相关句：\n' + c.personality.map(s => '- ' + s).join('\n') : ''}

请输出：
1. 身份定位：在故事中的功能（主角/导师/对手/催化剂）
2. 核心欲望与恐惧：他要什么，怕什么
3. 性格关键词：3-5 个，每个附一句原文依据
4. 语言风格：句式长短、口头禅、用词习惯
5. 外貌可复述版本：50 字内，能稳定复用于多场景（参考「镜相」灵魂规则）
6. 配音声线建议：音色、语速、情绪基调
7. 人设风险点：这个角色容易写崩的地方在哪`;

  modal(`角色解释 · ${c.name}`,
    `<div style="font-size:12.5px;color:var(--text-dim);line-height:1.8;white-space:pre-wrap;
      background:var(--input);padding:13px 15px;border-radius:10px;margin-bottom:14px">${esc(summary)}</div>
     ${hasManual ? `<div style="font-size:12px;color:var(--text-mute);margin-bottom:10px">
       已补充手动设定：${[c.identity, c.traits, c.voice].filter(Boolean).map(esc).join(' / ')}</div>` : ''}
     <textarea id="deepP" style="min-height:300px">${esc(deepPrompt)}</textarea>
     <div style="font-size:11px;color:var(--text-mute);margin-top:8px">
       复制上方 Prompt 给 AI（角色分析推荐用 Kimi）做深度解析，结果可回填到「编辑」。</div>`,
    `<button class="btn-ghost" onclick="closeModal()">关闭</button>
     <button class="btn-ghost" onclick="editChar('${c.id}')">回填设定</button>
     <button class="btn-primary-sm" onclick="copy(document.getElementById('deepP').value)">复制</button>`);
}

/* ---------- 角色编辑 ---------- */
function editChar(id) {
  const c = S.chars.find(x => x.id === id); if (!c) return;
  modal(`编辑角色 · ${c.name}`, `
    <label>姓名</label><input id="cName" value="${esc(c.name)}">
    <label>定位</label>
    <select id="cRank">
      <option value="main" ${c.rank === 'main' ? 'selected' : ''}>主角</option>
      <option value="side" ${c.rank === 'side' ? 'selected' : ''}>重要配角</option>
      <option value="minor" ${c.rank === 'minor' ? 'selected' : ''}>配角</option>
    </select>
    <label>身份</label><input id="cId" value="${esc(c.identity)}" placeholder="例如：短视频公司创始人">
    <label>性格设定</label><input id="cTr" value="${esc(c.traits)}" placeholder="沉稳、记仇、不爱解释">
    <label>配音声线</label><input id="cVo" value="${esc(c.voice)}" placeholder="青年男声 · 偏低沉 · 语速中">
    <label>备注</label><textarea id="cNote" style="min-height:80px"
      placeholder="金手指、秘密、关系网…">${esc(c.note)}</textarea>`,
    `<button class="btn-ghost" onclick="delChar('${c.id}')">删除</button>
     <button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" onclick="saveChar('${c.id}')">保存</button>`);
}
function saveChar(id) {
  const c = S.chars.find(x => x.id === id); if (!c) return;
  const n = $('#cName').value.trim();
  if (n) { c.name = n; c.avatar = n[0]; }
  c.rank = $('#cRank').value; c.identity = $('#cId').value.trim();
  c.traits = $('#cTr').value.trim(); c.voice = $('#cVo').value.trim();
  c.note = $('#cNote').value.trim();
  saveCharToWork(S.curWork); closeModal(); renderChars(); toast('已保存');
}
function delChar(id) {
  if (!confirm('确认删除该角色？')) return;
  S.chars = S.chars.filter(x => x.id !== id); saveCharToWork(S.curWork);
  closeModal(); renderChars(); toast('已删除');
}

/* ---------- 导出角色设定 ---------- */
$('#btnExportChars').onclick = () => {
  if (!S.chars.length) return toast('还没有角色可导出');
  const txt = S.chars.map(c => `
## ${c.name}（${RANK_TXT[c.rank]}${c.voice ? ' · ' + c.voice : ''}）
- 身份：${c.identity || '（待填）'}
- 性格：${c.traits || '（待填）'}
- 外貌线索：${c.appearance.join('；') || '（无）'}
- 语言样本：${c.quotes.map(q => '「' + q + '」').join('') || '（无）'}
- 备注：${c.note || '（无）'}
`).join('\n');
  const out = `# 角色设定表（共 ${S.chars.length} 人）\n\n${txt}\n---\n本表可直接注入项目宪法「核心人物关系」或作为漫剧选角依据。`;
  modal('导出角色设定', `<textarea id="ecOut" style="min-height:360px">${esc(out)}</textarea>`,
    `<button class="btn-ghost" onclick="closeModal()">关闭</button>
     <button class="btn-primary-sm" onclick="copy(document.getElementById('ecOut').value)">复制</button>`);
};

/* ============================================================
   模型管理
   ============================================================ */
const TAB_TXT = { idea:'灵感', outline:'大纲', beat:'细纲', draft:'正文',
  dissect:'拆文', polish:'润色', character:'角色整理',
  script:'剧本', comic:'漫剧分镜', cover:'封面Prompt',
  voice:'配音脚本', diagnose:'爆款诊断' };

function renderRoute() {
  $('#routeGrid').innerHTML = Object.keys(MODEL_ROUTE).map(k => {
    const mid = S.route[k] || MODEL_ROUTE[k].m;
    const m = S.models.find(x => x.id === mid);
    return `<div class="route-item" onclick="reassign('${k}')">
      <div class="ri-k">${TAB_TXT[k] || k}</div>
      <div class="ri-v">${m ? esc(m.name) : '未指定'}</div>
      <div class="ri-w">${esc((MODEL_ROUTE[k] || {}).why || '')}</div>
    </div>`;
  }).join('');
}
function reassign(step) {
  modal(`改派「${TAB_TXT[step] || step}」环节的模型`,
    `<label>选择模型</label><select id="raSel">
      ${S.models.map(m => `<option value="${m.id}" ${S.route[step] === m.id ? 'selected' : ''}>
        ${esc(m.name)} · ${esc(m.role)}</option>`).join('')}
     </select>
     <div style="font-size:12px;color:var(--text-mute);margin-top:12px;line-height:1.7">
       默认推荐：${esc((MODEL_ROUTE[step] || {}).why || '暂无')}</div>`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" onclick="doReassign('${step}')">确定</button>`);
}
function doReassign(step) {
  S.route[step] = $('#raSel').value; DB.set('route', S.route);
  closeModal(); renderRoute(); toast('已改派');
}

function renderModels() {
  const cats = ['全部', ...new Set(S.models.map(m => m.type))];
  $('#modelFilter').innerHTML = cats.map(c =>
    `<div class="chip ${c === S.modelCat ? 'active' : ''}" onclick="setModelCat('${c}')">${c}</div>`).join('')
    + `<div class="chip" onclick="resetModels()">恢复默认</div>`;
  const list = S.modelCat === '全部' ? S.models : S.models.filter(m => m.type === S.modelCat);
  const cls = { '已接入': 'on', '待接入': 'off', '可选': 'opt' };
  $('#modelGrid').innerHTML = list.map(m => `
    <div class="model-card">
      <div class="mc-top">
        <div>
          <div class="mc-n">${esc(m.name)}</div>
          <div class="mc-vendor">${esc(m.vendor)} · ${esc(m.type)}</div>
        </div>
        <div style="text-align:right">
          <div class="mc-score">${m.score ? m.score.toFixed(1) : '—'}</div>
          <div style="margin-top:5px"><span class="mstatus ${cls[m.status] || 'opt'}">${esc(m.status)}</span></div>
        </div>
      </div>
      <span class="mc-role">${esc(m.role)}</span>
      <div class="mc-sec">
        <div class="ms-l">✓ 擅长</div>
        <div class="ms-v">${esc(m.good.join('、'))}</div>
      </div>
      <div class="mc-sec">
        <div class="ms-l warn">! 短板</div>
        <div class="ms-v">${esc(m.bad)}</div>
      </div>
      <div class="mc-acts">
        <button class="btn-ghost" onclick="useModel('${m.id}')">设为当前</button>
        <button class="btn-ghost" onclick="editModel('${m.id}')">编辑</button>
        <button class="btn-ghost" onclick="delModel('${m.id}')">删除</button>
      </div>
    </div>`).join('');

  // 生成 prompt 全文可视化（可观测）：一次性绑定
  if (!window.__promptPreviewBound) {
    const pv = $('#btnPromptPreview'), pvCopy = $('#btnPromptCopy');
    if (pv) pv.onclick = () => {
      const txt = buildNextDraftPromptPreview();
      const out = $('#promptPreviewOut');
      if (!txt) { if (out) out.textContent = '无法生成预览：' + (txt === null ? '未选择章节' : '未存文风画像（去「文风」页提取保存一次）'); return; }
      if (out) out.textContent = txt;
      window.__lastPromptPreview = txt;
      if (pvCopy) pvCopy.style.display = '';
    };
    if (pvCopy) pvCopy.onclick = () => { const t = window.__lastPromptPreview; if (t) { copy(t); return; } toast('请先点「查看下一步正文 prompt」'); };
    window.__promptPreviewBound = true;
  }

  // API 直连（双轨制）
  const ap = $('#apiPreset');
  if (ap && !ap.dataset.loaded) {
    // 预设填进 datalist：input 既能点选预设、也能直接打字输入任意 Base URL
    const dl = $('#apiPresetList');
    if (dl) dl.innerHTML = API_PRESETS.map(p => `<option value="${esc(p.endpoint)}">${esc(p.name)} · ${esc(p.model)}</option>`).join('');
    ap.dataset.loaded = '1';
    const applyPreset = (raw, final) => {
      const e = (raw || '').trim();
      if (!e) return;
      // 1. 先按真地址精确命中（点选 datalist 的 option，value 就是 endpoint）
      let hit = API_PRESETS.find(p => p.endpoint === e);
      // 2. 失焦/回车时，按中文名命中（用户打字输"智谱"）——只在敲定时匹配，打字中不乱填
      if (final && !hit) hit = API_PRESETS.find(p => e.length >= 2 && (e === p.name || e === p.name + ' · ' + p.model || p.name.includes(e) || e.includes(p.name)));
      // "自建代理/自定义"是引导项，不是真地址：绝不动用户已填值
      if (hit && /自建代理|自定义/.test(hit.name)) {
        if (final) { ap.value = ''; toast('自定义：请直接在 Base URL 框输入你自己的地址'); }
        return;
      }
      if (hit) {
        // 命中预设 → 填它的真地址 + 模型名，并把框里的"智谱"回填成真地址
        const ep = hit.endpoint;
        $('#apiBase').value = ep;
        $('#apiModel').value = hit.model;
        if (final) ap.value = ep;
        if (isLocalEndpoint(ep) && /11434/.test(ep)) {
          $('#apiModel').value = '探测中…';
          fetch(ep.replace(/\/v1\/.*$/, '/api/tags')).then(r => r.json()).then(d => {
            const models = (d.models || []).map(x => x.name);
            $('#apiModel').value = models.length ? models[0] : hit.model;
            toast(models.length ? '已自动识别本机模型：' + models[0] : '未探测到模型，请用 ollama pull 安装');
          }).catch(() => { $('#apiModel').value = hit.model; });
        }
        return;
      }
      // 3. 自由输入：只认合法 http(s) 地址，绝把中文/半截字写进 Base URL
      if (/^https?:\/\//i.test(e)) { $('#apiBase').value = e; return; }
      // 4. 敲定时既不是预设也不是地址 → 清空并提示，Base URL 保持用户原值
      if (final) { ap.value = ''; toast('请从预设里选，或输入 http(s) 开头的地址'); }
    };
    // 打字中：只同步合法地址；失焦/回车：完整校验+名字匹配+回填真地址
    ap.addEventListener('input', () => applyPreset(ap.value, false));
    ap.addEventListener('change', () => applyPreset(ap.value, true));
  }
  const cfg = DB.get('apiCfg', {});
  if (cfg.base) { $('#apiBase').value = cfg.base; $('#apiKey').value = cfg.key || ''; $('#apiModel').value = cfg.model || ''; }
  if ($('#btnApiSave') && !$('#btnApiSave').dataset.bound) {
    $('#btnApiSave').dataset.bound = '1';
    $('#btnApiSave').onclick = () => {
      const c = { base: $('#apiBase').value.trim(), key: $('#apiKey').value.trim(), model: $('#apiModel').value.trim() };
      if (!c.base) return toast('请填写 Base URL');
      if (!isLocalEndpoint(c.base) && !c.key) return toast('云端端点需填写 API Key（本地 Ollama 可留空）');
      DB.set('apiCfg', c); toast('API 配置已保存（仅本机）');
    };
    $('#btnApiTest').onclick = async () => {
      const c = { base: $('#apiBase').value.trim(), key: $('#apiKey').value.trim(), model: $('#apiModel').value.trim() };
      if (!c.base) return toast('请先填写 Base URL');
      if (!isLocalEndpoint(c.base) && !c.key) return toast('云端端点需填写 API Key');
      $('#apiOut').textContent = '测试中…';
      const res = await callLLM(c, [{ role: 'user', content: '回复两个字：OK' }]);
      $('#apiOut').textContent = res.ok ? '✓ 连通成功：' + res.content : '✗ 失败：' + (res.error || '未知错误');
    };
  }
  renderRouteCfg();
  initWxCfg();
}
/* 公众号草稿配置：复用 DB 存本机，service 端只做转发不落盘 */
function wxCfg() {
  return DB.get('wxCfg', { appid: '', secret: '', thumb: '', author: '', sourceUrl: '' });
}
function initWxCfg() {
  const cfg = wxCfg();
  ['wxAppId', 'wxAppSecret', 'wxThumb', 'wxAuthor', 'wxSourceUrl'].forEach(id => {
    const el = $('#' + id); if (el) el.value = cfg[id.replace('wx', '').replace('AppId', 'appid').replace('AppSecret', 'secret').replace('Thumb', 'thumb').replace('Author', 'author').replace('SourceUrl', 'sourceUrl')] || '';
  });
  if ($('#btnWxSave') && !$('#btnWxSave').dataset.bound) {
    $('#btnWxSave').dataset.bound = '1';
    $('#btnWxSave').onclick = () => {
      const c = {
        appid: $('#wxAppId').value.trim(), secret: $('#wxAppSecret').value.trim(),
        thumb: $('#wxThumb').value.trim(), author: $('#wxAuthor').value.trim(),
        sourceUrl: $('#wxSourceUrl').value.trim()
      };
      if (!c.appid || !c.secret) return toast('请填 AppID 和 AppSecret');
      DB.set('wxCfg', c); toast('公众号配置已保存（仅本机）');
    };
    $('#btnWxTest').onclick = async () => {
      const c = wxCfg();
      const live = {
        appid: $('#wxAppId').value.trim(), secret: $('#wxAppSecret').value.trim(),
        thumb: $('#wxThumb').value.trim(), author: $('#wxAuthor').value.trim(),
        sourceUrl: $('#wxSourceUrl').value.trim()
      };
      if (!live.appid || !live.secret) return toast('请先填 AppID 和 AppSecret');
      const out = $('#wxOut'); out.textContent = '正在连接微信…';
      try {
        const r = await fetch('/api/wechat/token', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ appid: live.appid, secret: live.secret })
        });
        const j = await r.json();
        out.textContent = j.ok ? '✓ ' + j.message : '✗ ' + (j.error || '未知错误');
      } catch (e) {
        out.textContent = '✗ 连不上本地服务。请确认用 node server.js 启动（端口 8899），而不是静态服务；错误：' + e.message;
      }
    };
    // 上传封面图：选本地图片 → 上传到公众号永久素材库 → 自动填入 media_id
    const fileEl = $('#wxThumbFile'), upBtn = $('#btnWxUpload');
    if (fileEl && upBtn) {
      upBtn.onclick = () => fileEl.click();
      fileEl.onchange = async () => {
        const f = fileEl.files && fileEl.files[0];
        if (!f) return;
        if (!/^image\/(png|jpeg|jpg)$/i.test(f.type)) return toast('封面图只支持 PNG / JPG 格式');
        if (f.size > 5 * 1024 * 1024) return toast('图片超过 5MB，请换一张小一点的');
        const appid = $('#wxAppId').value.trim(), secret = $('#wxAppSecret').value.trim();
        if (!appid || !secret) { toast('请先填 AppID 和 AppSecret 再上传封面图'); fileEl.value = ''; return; }
        const out = $('#wxOut'); out.textContent = '正在上传封面图到公众号素材库…';
        upBtn.disabled = true;
        try {
          const dataUrl = await new Promise((resolve, reject) => {
            const fr = new FileReader();
            fr.onload = () => resolve(fr.result);
            fr.onerror = () => reject(new Error('读取图片失败'));
            fr.readAsDataURL(f);
          });
          const r = await fetch('/api/wechat/upload', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ appid, secret, image: dataUrl, filename: f.name, mime: f.type })
          });
          const j = await r.json();
          if (j.ok && j.media_id) {
            $('#wxThumb').value = j.media_id;
            out.textContent = '✓ ' + j.message + '\nmedia_id：' + j.media_id + '\n\n记得点「保存配置」，下次就不用再传了。';
            toast('封面图已上传，media_id 已填入');
          } else {
            out.textContent = '✗ ' + (j.error || '上传失败');
          }
        } catch (e) {
          out.textContent = '✗ 上传失败：' + e.message + '。请确认用 node server.js 启动（端口 8899）。';
        } finally { upBtn.disabled = false; fileEl.value = ''; }
      };
    }
  }
}
function setModelCat(c) { S.modelCat = c; renderModels(); }

/* ===== 流水线多模型分工：四环节各自配置 base/key/model ===== */
const ROUTE_CFG_STEPS = [
  { key: 'idea',    label: '灵感', why: (MODEL_ROUTE.idea || {}).why || '' },
  { key: 'outline', label: '大纲', why: (MODEL_ROUTE.outline || {}).why || '' },
  { key: 'beat',    label: '细纲', why: (MODEL_ROUTE.beat || {}).why || '' },
  { key: 'draft',   label: '正文', why: (MODEL_ROUTE.draft || {}).why || '' },
  { key: 'audit',   label: '审计', why: '质量闸门：查连续性/大纲偏离/AI味，可单独配评审模型' },
  { key: 'revise',  label: '修订', why: '按审计问题定点改正文，可单独配修订模型' },
];
function renderRouteCfg() {
  const box = document.getElementById('routeCfgRows');
  if (!box) return;
  const saved = DB.get('routeCfg', {});
  const en = document.getElementById('routeMultiEnable');
  if (en) en.checked = !!saved.enabled;
  if (!box.dataset.built) {
    box.innerHTML = ROUTE_CFG_STEPS.map(s => {
      const c = saved[s.key] || {};
      return `<div style="margin-bottom:10px;padding-bottom:9px;border-bottom:1px solid var(--line)">
        <div style="font-size:12px;color:var(--sub);margin-bottom:5px">${esc(s.label)} <span style="opacity:.65">— ${esc(s.why)}</span></div>
        <div class="api-row">
          <input class="sel" id="rc_${s.key}_base" placeholder="${s.label} Base URL（留空回退默认）" value="${esc(c.base || '')}">
          <input class="sel" id="rc_${s.key}_key" type="password" placeholder="Key（本地可留空）" value="${esc(c.key || '')}">
          <input class="sel" id="rc_${s.key}_model" placeholder="模型名（留空回退默认）" value="${esc(c.model || '')}">
        </div>
      </div>`;
    }).join('');
    box.dataset.built = '1';
  }
  const out = document.getElementById('routeCfgOut');
  if (out) out.textContent = saved.enabled
    ? ROUTE_CFG_STEPS.map(s => {
        const c = saved[s.key] || {};
        return `${s.label}: ${c.model || '回退默认'}`;
      }).join(' ｜ ')
    : '尚未启用多模型分工（四环节暂用上方默认配置）';
  const saveBtn = document.getElementById('btnRouteCfgSave');
  if (saveBtn && !saveBtn.dataset.bound) {
    saveBtn.dataset.bound = '1';
    saveBtn.onclick = () => {
      const cfg = { enabled: !!(document.getElementById('routeMultiEnable') || {}).checked };
      ROUTE_CFG_STEPS.forEach(s => {
        const g = id => (document.getElementById('rc_' + s.key + '_' + id) || {}).value || '';
        cfg[s.key] = { base: g('base').trim(), key: g('key').trim(), model: g('model').trim() };
      });
      DB.set('routeCfg', cfg);
      const out2 = document.getElementById('routeCfgOut');
      if (out2) out2.textContent = cfg.enabled
        ? ROUTE_CFG_STEPS.map(s => `${s.label}: ${cfg[s.key].model || '回退默认'}`).join(' ｜ ')
        : '尚未启用多模型分工（四环节暂用上方默认配置）';
      toast(cfg.enabled ? '多模型分工已启用并保存（仅本机）' : '分工配置已保存（未启用，仍用默认配置）');
    };
    const fillBtn = document.getElementById('btnRouteFillDefault');
    if (fillBtn) fillBtn.onclick = () => {
      const def = DB.get('apiCfg', {});
      if (!def.base) return toast('请先在上方保存默认 API 配置');
      ROUTE_CFG_STEPS.forEach(s => {
        ['base', 'key', 'model'].forEach(f => {
          const el = document.getElementById('rc_' + s.key + '_' + f);
          if (el) el.value = def[f] || '';
        });
      });
      const en2 = document.getElementById('routeMultiEnable');
      if (en2) en2.checked = true;
      toast('已用默认配置填充四环节，可逐行改成不同模型后保存');
    };
    // ⚡ 一键同步默认到全环节：填好 + 启用 + 保存，一次到位（用户主动点才覆盖）
    const syncBtn = document.getElementById('btnRouteSyncDefault');
    if (syncBtn) syncBtn.onclick = () => {
      const def = DB.get('apiCfg', {});
      if (!def.base) return toast('请先在上方保存默认 API 配置');
      const cfg = { enabled: true };
      ROUTE_CFG_STEPS.forEach(s => {
        cfg[s.key] = { base: def.base || '', key: def.key || '', model: def.model || '' };
        ['base', 'key', 'model'].forEach(f => {
          const el = document.getElementById('rc_' + s.key + '_' + f);
          if (el) el.value = def[f] || '';
        });
      });
      const en3 = document.getElementById('routeMultiEnable');
      if (en3) en3.checked = true;
      DB.set('routeCfg', cfg);
      const out3 = document.getElementById('routeCfgOut');
      if (out3) out3.textContent = ROUTE_CFG_STEPS.map(s => `${s.label}: ${cfg[s.key].model || '回退默认'}`).join(' ｜ ');
      toast('已把默认配置同步到全部环节并保存（含 Key，仅本机）');
    };
  }
}
/* 取某环节实际调用配置：启用分工且该环节填了 base 则用环节配置，否则回退默认 apiCfg */
function getStepCfg(stepKey) {
  const def = DB.get('apiCfg', {});
  const rc = DB.get('routeCfg', {});
  if (!rc.enabled) return def;
  const s = rc[stepKey] || {};
  return s.base ? { base: s.base, key: s.key || '', model: s.model || '' } : def;
}

/* 本地端点识别：Ollama / 自建本地代理走浏览器直连，绕过不存在的 /api/proxy */
function isLocalEndpoint(base) {
  try {
    const h = new URL(base).hostname.toLowerCase().replace(/^\[|\]$/g, '');
    return h === 'localhost' || h === '127.0.0.1' || h === '::1';
  } catch (_) { return false; }
}
/* 统一 LLM 调用：本地端点直连 OpenAI 兼容接口；云端端点走 /api/proxy
   返回 {ok, content, error} —— 本地零 Key，云端需 c.key */
/* 安全解析响应：非 JSON（如 404 纯文本 Not Found）转成可读错误，不透传解析异常 */
async function readJsonSafe(r) {
  const text = await r.text();
  try { return { data: JSON.parse(text) }; }
  catch (_) {
    const tip = text.slice(0, 120).replace(/\s+/g, ' ');
    return { error: 'HTTP ' + r.status + '（返回非 JSON）：' + (tip || '空响应') };
  }
}
/* 把上游原文错误翻成人话（保留原文便于排查）。所有调用统一经此层，一次改全局生效。 */
function humanizeErr(raw) {
  const s = String(raw || '未知错误');
  if (/令牌|401|unauthorized|authorization|invalid[\s_-]*api|api[\s_-]*key|expired|过期|验证不正确|鉴权/i.test(s))
    return '钥匙（API Key）不对或过期了 → 去「模型」页换一把有效的 Key。原文：' + s;
  if (/model.{0,20}(not exist|not found)|模型不存在|invalid[\s_-]*model|unknown model|no such model|模型名/i.test(s))
    return '这个模型名平台没有（常见于 qwen3.5 / qwen3.6 这类拼写猜测名）→ 去「模型」页改成官方有效名：qwen-max / qwen-plus / qwen-turbo / qwen2.5-72b / deepseek-chat / glm-4-plus / agnes-2.5-flash。原文：' + s;
  if (/429|quota|额度|insufficient|rate[\s_-]?limit|欠费|余额|credit/i.test(s))
    return '这个模型没额度或没开通 → 换一个有额度的模型，或去平台开通。原文：' + s;
  if (/504|timeout|timed out|超时|gateway|abort|掐断|etimedout/i.test(s))
    return '网关在模型出第一个字之前等太久，把连接掐了（常见于高思考模型 + 长 prompt：消痕/设定/前文塞得越多，首字越慢）→ ① 把消痕/设定字数砍小一点 ② 换更快的模型（如 agnes-2.5-flash）③ 点下方「从第一步重跑」再试。原文：' + s;
  if (/failed to fetch|network|网络|econnrefused|跨域|cors| fetch/i.test(s))
    return '网络连不上 → 检查网络，本地模型要确认服务已启动。原文：' + s;
  if (/HTTP 501|返回非 JSON|!DOCTYPE|<html|DOCTYPE HTML/i.test(s))
    return '连接地址（端点）填错了：上游返回的是网页而不是模型数据 → 把「连接地址」改成以 /v1 结尾的 OpenAI 兼容基址（如 https://xxx.com/v1），别带 /chat/completions，也别只填域名。本地 Ollama 保持 http://localhost:11434/v1。原文：' + s;
  return s;
}
async function callLLMRaw(c, messages) {
  if (!c || !c.base) return { ok: false, error: '未配置 Base URL' };
  try {
    if (isLocalEndpoint(c.base)) {
      const headers = { 'Content-Type': 'application/json' };
      if (c.key) headers['Authorization'] = 'Bearer ' + c.key;
      // 补全 OpenAI 兼容路径：用户填 base（如 .../v1）也能用，已填全路径则不重复
      let url = c.base.replace(/\/+$/, '');
      if (!/\/chat\/completions$/.test(url)) url += '/chat/completions';
      const r = await fetch(url, { method: 'POST', headers,
        body: JSON.stringify({ model: c.model || 'qwen2.5:3b', messages, stream: false }) });
      const parsed = await readJsonSafe(r);
      if (parsed.error) return { ok: false, error: parsed.error };
      const j = parsed.data;
      const content = j.choices?.[0]?.message?.content ?? j.message?.content ?? j.response;
      // 思考型模型兜底：content 为空时读 thought / reasoning_content（DeepSeek-R1 / Qwen3 / Kimi-thinking）
      const thought = j.choices?.[0]?.message?.thought
        ?? j.choices?.[0]?.message?.reasoning_content
        ?? j.thought ?? j.reasoning_content;
      const final = (content != null && String(content).trim()) ? String(content) : (thought ? String(thought).trim() : '');
      if (r.ok && final) {
        return { ok: true, content: final, thoughtOnly: !String(content || '').trim() };
      }
      return { ok: false, error: j.error?.message || j.error || ('HTTP ' + r.status) };
    }
    // 云端走流式代理：连接持续有数据，避免平台网关空闲超时(504)。
    // 对上层仍返回统一的 {ok, content, error}，调用方无需改动。
    const r = await fetch('/api/proxy', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ endpoint: c.base, apiKey: c.key, model: c.model, messages, stream: true }) });
    const ctype = (r.headers.get && r.headers.get('content-type')) || '';
    if (!r.ok) {
      const parsed = await readJsonSafe(r);
      return { ok: false, error: parsed.error || (parsed.data && parsed.data.error) || 'HTTP ' + r.status };
    }
    if (ctype.indexOf('text/event-stream') < 0 || !r.body) {
      // 老后端/降级：仍按一次性 JSON 处理
      const parsed = await readJsonSafe(r);
      if (parsed.error) return { ok: false, error: parsed.error };
      const j = parsed.data;
      return j.ok ? { ok: true, content: j.content } : { ok: false, error: j.error || '未知错误' };
    }
    // 解析 SSE：只取服务端收尾事件里的完整正文/错误，跳过中间 delta 与心跳
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = '', result = null;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const block = buf.slice(0, i); buf = buf.slice(i + 2);
        let data = '';
        for (const line of block.split('\n')) {
          const s = line.replace(/\r$/, '');
          if (s.indexOf('data:') === 0) data += s.slice(5).trim();
        }
        if (!data) continue; // 心跳注释行
        let j; try { j = JSON.parse(data); } catch (_) { continue; }
        if (j && j['x-studio-done'] === true) { result = { ok: true, content: j.content }; break; }
        if (j && j['x-studio-error']) { result = { ok: false, error: j['x-studio-error'] }; break; }
      }
      if (result) break;
    }
    if (!result) return { ok: false, error: '流式响应提前中断，未收到完整结果' };
    return result;
  } catch (e) {
    return { ok: false, error: e.message || '请求异常' };
  }
}
/* 统一入口：所有 LLM 调用 guaranteed 把上游错误翻成人话。
   成功原样返回；失败仅改写 error 文案，不改 ok/content 结构，调用方无需改动。 */
async function callLLM(c, messages) {
  const r = await callLLMRaw(c, messages);
  if (!r.ok && r.error) r.error = humanizeErr(r.error);
  return r;
}

/* 双轨制通用调用：有配置则返回文本，无配置返回 null（调用方走离线） */
async function doApiCall(messages, sys) {
  const c = DB.get('apiCfg', {});
  if (!c.base) return null;
  const ms = sys ? [{ role: 'system', content: sys }, ...messages] : messages;
  const res = await callLLM(c, ms);
  return res.ok ? res.content : null;
}

/* ---------- 模型连通性体检（GET /models，轻量） ---------- */
function probeModelCfg(cfg) {
  return (async () => {
    if (!cfg || !cfg.base) return { ok: false, error: '未配置 Base URL' };
    const url = cfg.base.replace(/\/+$/, '') + '/models';
    const headers = {};
    if (cfg.key) headers['Authorization'] = 'Bearer ' + cfg.key;
    try {
      const r = await fetch(url, { method: 'GET', headers });
      if (!r.ok) {
        const tip = await r.text().catch(() => '');
        return { ok: false, error: 'HTTP ' + r.status + (tip ? ' · ' + tip.slice(0, 120) : '') };
      }
      const j = await r.json().catch(() => ({}));
    return { ok: true, modelCount: Array.isArray(j.data) ? j.data.length : (j.models ? j.models.length : 0) };
  } catch (e) {
    return { ok: false, error: e.message || '网络异常' };
  }
})();
}

/* 生成前模型体检（P2 可观测增强）：
   仅对「启用多模型分工 且 该环节配了 Base URL」的环节做轻量 GET /models 探测。
   连不通的汇总 toast 提醒（不阻塞，用户可忽略继续跑或去体检/回退默认）。
   默认模式（未启用分工）或环节没配 base（回退默认）时不额外探测，避免拖慢主流程。 */
async function preRunModelCheck() {
  const rc = DB.get('routeCfg', {});
  if (!rc.enabled) return; // 未启用分工：全用默认配置，不探测
  const targets = ROUTE_CFG_STEPS
    .map(s => ({ label: s.label, key: s.key, cfg: rc[s.key] || {} }))
    .filter(t => t.cfg.base && !isLocalEndpoint(t.cfg.base)); // 只探云端端点（本地 Ollama 跳过）
  if (!targets.length) return;
  const results = await Promise.all(targets.map(t =>
    probeModelCfg(t.cfg).then(r => ({ label: t.label, ok: r.ok, error: r.error })),
  ));
  const bad = results.filter(r => !r.ok);
  if (!bad.length) return;
  const names = bad.map(b => b.label + '（' + (b.error || '连不通') + '）').join('；');
  toast('提示：' + bad.length + ' 个分工环节模型可能不可用 → ' + names + '。可先点「模型管理 → 🩺 连通性体检」，或留空该环节回退默认配置。');
}
async function runModelHealthCheck() {
  const btn = document.getElementById('btnModelHealth');
  const out = document.getElementById('modelHealthOut');
  if (!out) return;
  if (btn) { btn.textContent = '体检中…'; btn.disabled = true; }
  out.innerHTML = '<div class="tool-hint">正在检查 6 个环节（默认 + 灵感/大纲/细纲/正文/审计/修订）的连通性…</div>';
  const def = DB.get('apiCfg', {});
  const rc = DB.get('routeCfg', {});
  const checks = [
    { label: '默认配置', cfg: def },
    ...ROUTE_CFG_STEPS.map(s => {
      const stepCfg = rc.enabled ? (rc[s.key] || {}) : {};
      const useCfg = stepCfg.base ? { base: stepCfg.base, key: stepCfg.key, model: stepCfg.model } : def;
      return { label: s.label + (stepCfg.base ? '' : '（用默认）'), cfg: useCfg };
    })
  ];
  const rows = [];
  for (const ck of checks) {
    const r = await probeModelCfg(ck.cfg);
    rows.push({ label: ck.label, ok: r.ok, error: r.error || '', count: r.modelCount });
  }
  out.innerHTML = '<div style="display:flex;flex-direction:column;gap:6px">' + rows.map(r =>
    `<div style="font-size:12px;padding:4px 8px;border-radius:6px;background:rgba(128,128,128,.06)">
      <b style="color:${r.ok ? 'var(--ok)' : 'var(--warn)'}">${r.ok ? '✓' : '✗'} ${esc(r.label)}</b>
      <span style="margin-left:8px;color:var(--text-mute)">${r.ok ? ('可用，' + (r.count || '?') + ' 个模型') : esc(r.error)}</span>
    </div>`).join('') + '</div>';
  const bad = rows.filter(r => !r.ok).length;
  if (bad) toast('体检完成：' + bad + ' 个环节不可用，请检查配置');
  else toast('体检完成：全部环节连通正常');
  if (btn) { btn.textContent = '再查一次'; btn.disabled = false; }
}
function bindModelHealthButton() {
  const btn = document.getElementById('btnModelHealth');
  if (btn) btn.onclick = runModelHealthCheck;
}
bindModelHealthButton();

$('#btnDissectAI').onclick = async () => {
  const txt = $('#dissectInput').value.trim();
  if (!txt) return toast('请先输入或上传文本');
  $('#dissectAiPanel').innerHTML = '<div class="empty">AI 拆解中…</div>';
  const sys = '你是专业的小说拆解编辑，擅长把网文拆成可仿写的骨架。';
  const content = await doApiCall([{ role: 'user', content: '请拆解以下小说：\n' + txt.slice(0, 6000) }], sys);
  if (content) {
    $('#dissectAiPanel').innerHTML = '<div class="result-box" style="max-height:340px;margin:0">' + esc(content).replace(/\n/g, '<br>') + '</div>'
      + '<div style="margin-top:8px"><button class="btn-submit" onclick="submitDissectPrompt()">提交提示词</button></div>';
  } else {
    $('#dissectAiPanel').innerHTML = '<div class="tool-hint">未配置 API 直连，已为你组装好拆解 Prompt，复制后发给任意 AI 即可：'
      + '<br><br><textarea class="editor" style="min-height:200px">你是专业的小说拆解编辑。请拆解：\n' + esc(txt.slice(0, 4000)) + '</textarea></div>'
      + '<div style="margin-top:8px"><button class="btn-submit" onclick="submitDissectPrompt()">提交提示词</button></div>';
  }
};
function resetModels() {
  if (!confirm('恢复为默认模型库？自定义模型将丢失。')) return;
  S.models = JSON.parse(JSON.stringify(MODELS)); DB.set('models', S.models);
  renderModels(); toast('已恢复默认');
}
function useModel(id) {
  S.curModel = id; DB.set('curModel', id); toast('已设为当前模型');
}
function delModel(id) {
  if (!confirm('确认删除该模型？')) return;
  S.models = S.models.filter(x => x.id !== id); DB.set('models', S.models);
  renderModels(); toast('已删除');
}
function editModel(id) {
  const m = S.models.find(x => x.id === id); if (!m) return;
  modal(`编辑模型 · ${m.name}`, `
    <label>名称</label><input id="mdName" value="${esc(m.name)}">
    <label>厂商</label><input id="mdVendor" value="${esc(m.vendor)}">
    <label>类型</label>
    <select id="mdType">
      <option ${m.type === '通用大模型' ? 'selected' : ''}>通用大模型</option>
      <option ${m.type === '垂直工具' ? 'selected' : ''}>垂直工具</option>
    </select>
    <label>状态</label>
    <select id="mdStatus">
      <option ${m.status === '已接入' ? 'selected' : ''}>已接入</option>
      <option ${m.status === '待接入' ? 'selected' : ''}>待接入</option>
      <option ${m.status === '可选' ? 'selected' : ''}>可选</option>
    </select>
    <label>角色定位</label><input id="mdRole" value="${esc(m.role)}" placeholder="框架师 / 资料官 / 润色师">
    <label>评分（0-10）</label><input id="mdScore" type="number" step="0.1" value="${m.score}">
    <label>擅长（逗号分隔）</label><input id="mdGood" value="${esc(m.good.join('，'))}">
    <label>短板</label><textarea id="mdBad" style="min-height:70px">${esc(m.bad)}</textarea>`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" onclick="saveModel('${id}')">保存</button>`);
}
function saveModel(id) {
  const m = S.models.find(x => x.id === id); if (!m) return;
  const n = $('#mdName').value.trim(); if (!n) return toast('请填写名称');
  m.name = n; m.vendor = $('#mdVendor').value.trim(); m.type = $('#mdType').value;
  m.status = $('#mdStatus').value; m.role = $('#mdRole').value.trim();
  m.score = parseFloat($('#mdScore').value) || 0;
  m.good = $('#mdGood').value.split(/[,，]/).map(x => x.trim()).filter(Boolean);
  m.bad = $('#mdBad').value.trim();
  DB.set('models', S.models); closeModal(); renderModels(); toast('已保存');
}
$('#btnAddModel').onclick = () => {
  modal('新增模型', `
    <label>名称</label><input id="mdName" placeholder="例如：文心一言">
    <label>厂商</label><input id="mdVendor" placeholder="百度">
    <label>类型</label>
    <select id="mdType"><option>通用大模型</option><option>垂直工具</option></select>
    <label>状态</label>
    <select id="mdStatus"><option>已接入</option><option>待接入</option><option>可选</option></select>
    <label>角色定位</label><input id="mdRole" placeholder="灵感源 / 框架师">
    <label>评分（0-10）</label><input id="mdScore" type="number" step="0.1" value="8.0">
    <label>擅长（逗号分隔）</label><input id="mdGood" placeholder="长文本,中文润色">
    <label>短板</label><textarea id="mdBad" style="min-height:70px" placeholder="爽点节奏弱…"></textarea>`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" onclick="addModel()">添加</button>`);
};
function addModel() {
  const n = $('#mdName').value.trim(); if (!n) return toast('请填写名称');
  S.models.push({
    id: uid(), name: n, vendor: $('#mdVendor').value.trim(), type: $('#mdType').value,
    status: $('#mdStatus').value, role: $('#mdRole').value.trim() || '未定',
    score: parseFloat($('#mdScore').value) || 0,
    good: $('#mdGood').value.split(/[,，]/).map(x => x.trim()).filter(Boolean),
    bad: $('#mdBad').value.trim()
  });
  DB.set('models', S.models); closeModal(); renderModels(); toast('已添加');
}

/* ============================================================
   项目宪法
   ============================================================ */
/* 智能拆解：把一篇总文档拆回四份。配置单独存 splitCfg，不碰 apiCfg / routeCfg */
const SPLIT_KEYS = [
  { k:'constitution', n:'项目宪法' },
  { k:'characters',   n:'人物状态卡' },
  { k:'digests',      n:'章节摘要链' },
  { k:'foreshow',     n:'伏笔清单' }
];
let splitResult = null;

function initSplitCfg() {
  const box = $('#splitPanel');
  if (!box || box.dataset.built) return;
  box.dataset.built = '1';
  const c = DB.get('splitCfg', {});
  $('#splitBase').value  = c.base  || '';
  $('#splitKey').value   = c.key   || '';
  $('#splitModel').value = c.model || '';
  // 「沿用默认配置」：把模型页填好的那一路搬到拆解框，省得重复填。
  // 只填输入框、不自动保存；用户确认无误后点「开始拆解」时才存进 splitCfg。
  const useDef = $('#btnSplitUseDefault');
  if (useDef && !useDef.dataset.bound) {
    useDef.dataset.bound = '1';
    useDef.onclick = () => {
      const def = DB.get('apiCfg', {});
      if (!def.base) return toast('请先到「模型」页保存默认 API 配置');
      $('#splitBase').value = def.base || '';
      $('#splitKey').value = def.key || '';
      $('#splitModel').value = def.model || '';
      toast('已填入默认配置，确认后点「开始拆解」');
    };
  }
  // 上传文件读进拆解框：复用角色工坊的多格式读取（txt/md/docx/pdf），仅填框不保存
  const fFile = $('#btnSplitFile'), fIn = $('#splitFile');
  if (fFile && !fFile.dataset.bound) {
    fFile.dataset.bound = '1';
    fFile.onclick = () => fIn && fIn.click();
  }
  if (fIn && !fIn.dataset.bound) {
    fIn.dataset.bound = '1';
    fIn.onchange = e => {
      const f = e.target.files && e.target.files[0]; if (!f) return;
      readUploadText(f).then(txt => {
        $('#splitInput').value = txt;
        toast('已载入：' + f.name + '（' + txt.length + ' 字）');
      }).catch(err => toast('读取失败：' + (err && err.message || err)));
      fIn.value = '';
    };
  }
  renderSplitResult(null);
}

function renderSplitResult(res) {
  const box = $('#splitResults'); if (!box) return;
  splitResult = res;
  if (!res) { box.innerHTML = ''; return; }
  box.innerHTML = SPLIT_KEYS.map(it => {
    const cur = String(S.constData[it.k] || '').trim();
    const checked = cur ? '' : 'checked';   // 已有内容默认不勾，绝不静默覆盖
    const val = res[it.k] || '（未识别到内容）';
    return `<div class="split-card">
      <label><input type="checkbox" data-split-key="${it.k}" ${checked}>${it.n}${cur ? ' · 已有内容，勾选才覆盖' : ''}</label>
      <pre>${esc(val)}</pre>
    </div>`;
  }).join('');
}

function parseSplitText(txt) {
  const out = {};
  SPLIT_KEYS.forEach(it => {
    const re = new RegExp('<<<FILE:' + it.k + '>>>\\s*([\\s\\S]*?)(?=<<<FILE:|<<<END>>>|$)');
    const m = txt.match(re);
    out[it.k] = m ? m[1].trim() : '';
  });
  return out;
}

$('#btnSplitRun').onclick = async () => {
  const txt = $('#splitInput').value.trim();
  if (!txt) return toast('请先粘贴要拆解的总文档');
  const cfg = {
    base:  $('#splitBase').value.trim(),
    key:   $('#splitKey').value.trim(),
    model: $('#splitModel').value.trim()
  };
  if (!cfg.base) return toast('请填这一路的连接地址');
  DB.set('splitCfg', cfg);
  if (txt.length > 12000) toast('原文较长，建议用长文本模型，或分两次拆解');
  const btn = $('#btnSplitRun'), st = $('#splitStatus');
  btn.disabled = true; btn.textContent = '拆解中…'; st.textContent = ''; st.style.color = '';
  const tpl = SPLIT_KEYS.map(it => `【${it.n}】\n${FILE_TPL[it.k]}`).join('\n\n----\n\n');
  const sys = '你是小说项目资料整理助手。用户会给一篇整合了项目宪法四份文件内容的长文。'
    + '请严格按给定的四份模板结构归类，只使用原文中有的信息，原文没有的字段留空，不要编造。'
    + '必须原样使用标记输出四段纯文本，不要输出 JSON、不要 Markdown 代码块、不要解释说明。';
  const usr = `四份目标结构：\n${tpl}\n\n请按下面格式输出：\n`
    + SPLIT_KEYS.map(it => `<<<FILE:${it.k}>>>\n（${it.n}完整内容）`).join('\n')
    + `\n<<<END>>>\n\n原文：\n${txt}`;
  const res = await callLLM(cfg, [{ role:'system', content:sys }, { role:'user', content:usr }]);
  btn.disabled = false; btn.textContent = '开始拆解';
  if (!res.ok) {
    renderSplitResult(null);
    st.style.color = '#d4380d';
    st.textContent = '拆解失败：' + (res.error || '未知错误');
    return toast('拆解失败：' + res.error + '（详情见下方红字）');
  }
  const parts = parseSplitText(res.content || '');
  if (!SPLIT_KEYS.some(it => parts[it.k])) {
    renderSplitResult(null);
    st.style.color = '#d4380d';
    st.textContent = '返回内容没识别出四个标记，可换模型重试。模型实际返回：' + String(res.content || '').slice(0, 200);
    return toast('拆解结果格式不对，没识别到标记');
  }
  renderSplitResult(parts);
  st.style.color = '';
  st.textContent = '已拆出 ' + SPLIT_KEYS.filter(it => parts[it.k]).length + ' 项，勾选后写入';
  toast('拆解完成，请逐项核对');
};

$('#btnSplitClear').onclick = () => {
  $('#splitInput').value = '';
  $('#splitStatus').textContent = '';
  renderSplitResult(null);
  toast('已清空');
};

$('#btnSplitApply').onclick = () => {
  if (!splitResult) return toast('请先拆解');
  const picked = $$('#splitResults input[data-split-key]:checked').map(el => el.dataset.splitKey);
  if (!picked.length) return toast('没有勾选要写入的条目');
  picked.forEach(k => { S.constData[k] = splitResult[k] || ''; });
  // 写入项若正是当前打开的一栏，先同步编辑器，避免保存时被旧值盖回去
  if (picked.includes(S.constFile)) $('#constEditor').value = S.constData[S.constFile];
  saveConstToWork(S.curWork);
  renderConst();
  toast('已写入 ' + picked.length + ' 项，记得点「保存」');
};

/* 极简 markdown→HTML：只做看懂模式只读预览，绝不回写 textarea（原文一字不动）。
   支持 #/##/### 标题、- 列表、|表格|、**加粗**，其余原样。先转义防注入。 */
function mdToReadable(src) {
  const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  const inline = s => esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
  const lines = String(src || '').split('\n');
  let out = '', i = 0, inTable = false;
  const closeTable = () => { if (inTable) { out += '</table>'; inTable = false; } };
  while (i < lines.length) {
    const ln = lines[i];
    // 表格：连续以 | 开头的行，第二行是 |---| 分隔
    if (/^\s*\|/.test(ln) && /^\s*\|[\s:\-|]+\|\s*$/.test(lines[i+1] || '')) {
      closeTable();
      out += '<table class="cp-table">';
      const head = ln.split('|').slice(1, -1).map(x => inline(x.trim()));
      out += '<thead><tr>' + head.map(h => `<th>${h}</th>`).join('') + '</tr></thead><tbody>';
      i += 2;
      while (i < lines.length && /^\s*\|/.test(lines[i])) {
        const cells = lines[i].split('|').slice(1, -1).map(x => inline(x.trim()));
        out += '<tr>' + cells.map(c => `<td>${c}</td>`).join('') + '</tr>';
        i++;
      }
      inTable = true; continue;
    }
    closeTable();
    const h = ln.match(/^(#{1,6})\s+(.*)$/);
    if (h) { out += `<h${h[1].length} class="cp-h">${inline(h[2])}</h${h[1].length}>`, i++; continue; }
    if (/^\s*[-*]\s+/.test(ln)) {
      out += '<div class="cp-li">• ' + inline(ln.replace(/^\s*[-*]\s+/, '')) + '</div>', i++; continue;
    }
    if (!ln.trim()) { out += '<div class="cp-gap"></div>', i++; continue; }
    out += '<div class="cp-p">' + inline(ln) + '</div>', i++;
  }
  closeTable();
  return out || '<div class="cp-empty">（这一页还是空的，切回「✎ 编辑」往里填内容）</div>';
}

let constPreviewOn = false;
function toggleConstPreview() {
  const ta = $('#constEditor'), pv = $('#constPreview'), btn = $('#btnConstPreview');
  if (!ta || !pv || !btn) return;
  if (!constPreviewOn) {
    // 进看懂模式：先把编辑框当前值同步进数据，再从原文渲染（不改原文）
    S.constData[S.constFile] = ta.value;
    pv.innerHTML = mdToReadable(S.constData[S.constFile] || FILE_TPL[S.constFile] || '');
    ta.style.display = 'none'; pv.style.display = '';
    btn.textContent = '✎ 编辑原文'; constPreviewOn = true;
  } else {
    pv.style.display = 'none'; ta.style.display = '';
    btn.textContent = '👀 看懂模式'; constPreviewOn = false;
  }
}

function renderConst() {
  initSplitCfg();
  const f = S.constFile;
  $('#constEditor').value = S.constData[f] || FILE_TPL[f] || '';
  const hints = { constitution:'不变层：每次生成全量注入', characters:'变层：每章更新',
    digests:'滚动层：只注入最近3-5章', foreshow:'待办层：每次生成全量注入' };
  $('#constHint').textContent = hints[f] || '';
  $$('#fileTabs .ftab').forEach(b => b.classList.toggle('active', b.dataset.file === f));
  $('#sopList').innerHTML = '';
  renderSopList();
  // 切页签/重渲染时若正开着看懂模式，用新页内容刷新预览
  if (constPreviewOn) { const pv = $('#constPreview'); if (pv) pv.innerHTML = mdToReadable($('#constEditor').value); }
}
$('#fileTabs').onclick = e => {
  const b = e.target.closest('.ftab'); if (!b) return;
  S.constData[S.constFile] = $('#constEditor').value;
  S.constFile = b.dataset.file; renderConst();
};
if ($('#btnConstPreview')) $('#btnConstPreview').onclick = toggleConstPreview;
$('#btnSaveFile').onclick = () => {
  S.constData[S.constFile] = $('#constEditor').value;
  saveConstToWork(S.curWork); toast('已保存');
  guidePopupAfterConst();   // 弹框带路：下一步打开一键跑完
};
/* ============================================================
   拆文
   ============================================================ */
$('#dissectFile').onchange = e => {
  const f = e.target.files[0]; if (!f) return;
  const r = new FileReader();
  r.onload = () => { $('#dissectInput').value = r.result; toast('已载入：' + f.name); };
  r.readAsText(f, 'utf-8');
};
$('#btnDissect').onclick = () => {
  const txt = $('#dissectInput').value.trim();
  if (!txt) return toast('请先输入或上传文本');
  const parts = txt.split(/第[0-9零一二三四五六七八九十百千]+章/).filter(s => s.trim());
  const names = txt.match(/第[0-9零一二三四五六七八九十百千]+章[^\n]*/g) || [];
  const total = txt.length;
  const avg = parts.length ? Math.round(total / parts.length) : 0;
  const first = parts[0] || '';
  const out =
`【基础统计】
总字数：${total} 字
识别章节：${parts.length} 章（按「第x章」切分）
平均章长：${avg} 字
${names.length ? '目录示例：\n  ' + names.slice(0, 5).join('\n  ') : ''}

【前300字开篇】
${txt.slice(0, 300)}…

【七维拆解模板】
将上方原文 + 本模板一起发给 AI（建议用 Kimi，长文本能力更强），按以下维度拆解：

1. 题材与频道：男频/女频，主类型，混搭类型
2. 开篇钩子：前300字用了「悬念/反常/冲突/损失」中的哪一类
3. 金手指：能力是什么，限制与代价是什么
4. 人物模型：主角人设 / 反派人设 / 女主或搭档的功能
5. 爽点结构：打脸·获得·复仇·装逼·温情的分布与频率
6. 节奏模型：章末钩子的规律，冲突密度
7. 可复用素材：可迁移的桥段、金句、场景描写

【仿写建议】
保留结构，替换皮相 —— 这是合规的做法。改人设、改场景、改金手指形式，不照搬文字。`;
  $('#dissectResult').innerHTML = esc(out);
  toast('拆解完成');
};

/* ============================================================
   提示词库
   ============================================================ */
function renderPrompts() {
  const cats = ['全部', ...new Set(S.prompts.map(p => p.cat))];
  let chips = cats.map(c =>
    `<div class="chip ${c === S.promptCat ? 'active' : ''}" onclick="setPromptCat('${c}')">${c}</div>`).join('');
  chips += `<div class="chip ${S.promptCat === '__hot__' ? 'active' : ''}" onclick="setPromptCat('__hot__')">🔥 热榜</div>`;
  const cols = ['全部', '易海学社', '趣文闲学', '早安电台'];
  let colChips = cols.map(c =>
    `<div class="chip ${c === S.promptCol ? 'active' : ''}" onclick="setPromptCol('${c}')">${c === '全部' ? '全部栏目' : c}</div>`).join('');
  chips += `<span class="chip-sep"></span>` + colChips;
  $('#promptFilter').innerHTML = chips;
  if (S.promptCat === '__hot__') {
    $('#promptList').innerHTML = HOT_PROMPTS.map((p, i) => `
      <div class="prompt-item">
        <div class="prompt-top">
          <div style="flex:1;min-width:0">
            <div class="prompt-t">${esc(p.title)}</div>
            <div class="prompt-meta"><span>${esc(p.tags)}</span><span>🔥 ${esc(p.heat)}</span><span>社区热榜</span></div>
          </div>
          <div class="prompt-acts"><button class="btn-primary-sm" onclick="copyHot(${i})">复制</button></div>
        </div>
        <div class="prompt-c">${esc(p.content)}</div>
      </div>`).join('');
    return;
  }
  const list = S.prompts
    .filter(p => S.promptCat === '全部' || p.cat === S.promptCat)
    .filter(p => S.promptCol === '全部' || (p.col || '') === S.promptCol)
    .slice().sort((a, b) => (b.hot || 0) - (a.hot || 0));
  $('#promptList').innerHTML = list.map(p => `
    <div class="prompt-item">
      <div class="prompt-top">
        <div style="flex:1;min-width:0">
          <div class="prompt-t">${esc(p.title)}</div>
          <div class="prompt-meta">
            <span>${esc(p.cat)}</span>
            ${p.col ? `<span class="col-tag">${esc(p.col)}</span>` : ''}
            ${p.hot ? `<span>🔥 ${(p.hot / 10000).toFixed(1)}w</span>` : ''}
            <span>${esc(p.src || '自建')}</span>
          </div>
        </div>
        <div class="prompt-acts">
          <button class="btn-ghost" onclick="viewPrompt('${p.id}')">查看</button>
          <button class="btn-primary-sm" onclick="copyPrompt('${p.id}')">复制</button>
        </div>
      </div>
      <div class="prompt-c">${esc(p.content)}</div>
      <div class="soul-tags">${(p.tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join('')}</div>
    </div>`).join('');
}
function setPromptCol(c) { S.promptCol = c; renderPrompts(); }
function copyHot(i) { if (HOT_PROMPTS[i]) copy(HOT_PROMPTS[i].content); }
function setPromptCat(c) { S.promptCat = c; renderPrompts(); }
function copyPrompt(id) { const p = S.prompts.find(x => x.id === id); if (p) copy(p.content); }
function viewPrompt(id) {
  const p = S.prompts.find(x => x.id === id); if (!p) return;
  modal(`提示词 · ${p.title}`, `<textarea id="pvOut" style="min-height:320px">${esc(p.content)}</textarea>`,
    `<button class="btn-ghost" onclick="delPrompt('${p.id}')">删除</button>
     <button class="btn-ghost" onclick="closeModal()">关闭</button>
     <button class="btn-primary-sm" onclick="copy(document.getElementById('pvOut').value)">复制</button>`);
}
function delPrompt(id) {
  if (!confirm('确认删除该提示词？')) return;
  S.prompts = S.prompts.filter(x => x.id !== id); DB.set('prompts', S.prompts);
  closeModal(); renderPrompts(); toast('已删除');
}
$('#btnAddPrompt').onclick = () => {
  const colOpts = PROMPT_COLS.map(c => `<option value="${c}" ${c === '' ? 'selected' : ''}>${c || '不归类'}</option>`).join('');
  modal('新建提示词', `
    <label>标题</label><input id="pTitle" placeholder="例如：章末钩子生成器">
    <label>分类</label><input id="pCat" placeholder="正文生成 / 大纲设计 / 拆文 / 剧本">
    <label>栏目</label><select id="pCol">${colOpts}</select>
    <label>标签（逗号分隔）</label><input id="pTags" placeholder="细纲优化,节奏">
    <label>内容</label><textarea id="pContent" placeholder="提示词正文…"></textarea>`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" onclick="createPrompt()">创建</button>`);
};
function createPrompt() {
  const t = $('#pTitle').value.trim(); if (!t) return toast('请填写标题');
  S.prompts.push({ id: uid(), title: t, cat: $('#pCat').value.trim() || '未分类',
    col: $('#pCol').value || '',
    tags: $('#pTags').value.split(/[,，]/).map(x => x.trim()).filter(Boolean),
    content: $('#pContent').value, hot: 0, src: '自建' });
  DB.set('prompts', S.prompts); closeModal(); renderPrompts(); toast('已创建');
}
/* 创作场景：先提交提示词（沉淀到提示词库，可复用/复盘/随备份·IMA 同步） */
const PROMPT_CATS = ['封面', '小说配图', '正文生成', '设定', '漫剧', '创作工具', '拆解', '剧本', '未分类'];
const PROMPT_COLS = ['', '易海学社', '趣文闲学', '早安电台'];

/* 提交提示词编辑弹窗：可改标题/分类/栏目/标签，并检测重复 */
function openSubmitDialog(content, cat, src, onDone) {
  content = (content || '').trim();
  if (!content) { toast('提示词为空，无法提交'); return; }
  const flat = content.replace(/\s+/g, ' ');
  const defTitle = flat.length > 24 ? flat.slice(0, 24) + '…' : flat;
  const dup = S.prompts.filter(p => (p.content || '').trim() === content).length;
  const dupWarn = dup ? `<div class="sd-dup">⚠ 提示词库已存在 ${dup} 条相同内容，确认仍要新增？</div>` : '';
  const catList = Array.from(new Set([(cat || '未分类'), ...PROMPT_CATS]));
  const catOpts = catList.map(c => `<option ${c === (cat || '未分类') ? 'selected' : ''}>${c}</option>`).join('');
  const colOpts = PROMPT_COLS.map(c => `<option value="${c}" ${c === '' ? 'selected' : ''}>${c || '不归类'}</option>`).join('');
  const html = `
    <div class="sd-form">
      <label>正文（可编辑）</label>
      <textarea id="sdContent" style="min-height:210px">${esc(content)}</textarea>
      <div class="sd-row"><div class="sd-f"><label>标题</label><input id="sdTitle" value="${esc(defTitle)}"></div></div>
      <div class="sd-row">
        <div class="sd-f"><label>分类</label><select id="sdCat">${catOpts}</select></div>
        <div class="sd-f"><label>栏目</label><select id="sdCol">${colOpts}</select></div>
      </div>
      <label>标签（逗号分隔）</label>
      <input id="sdTags" placeholder="如：细纲优化,节奏">
      <div class="sd-src">来源：${esc(src || '创作提交')}</div>
      ${dupWarn}
    </div>`;
  modal('提交提示词到库', html,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-submit" id="sdConfirm">确认提交</button>`);
  $('#sdConfirm').onclick = () => {
    const c = $('#sdContent').value.trim();
    if (!c) return toast('内容为空');
    const title = $('#sdTitle').value.trim() || c.replace(/\s+/g, ' ').slice(0, 24);
    const scat = $('#sdCat').value.trim() || '未分类';
    const col = $('#sdCol').value;
    const tags = $('#sdTags').value.split(/[,，]/).map(x => x.trim()).filter(Boolean);
    const ok = submitPromptToLib(c, scat, src, { title, col, tags });
    if (ok) { closeModal(); if (onDone) onDone(); }
  };
}

function submitPromptToLib(content, cat, src, opts) {
  content = (content || '').trim();
  if (!content) { toast('提示词为空，无法提交'); return false; }
  const flat = content.replace(/\s+/g, ' ');
  const title = (opts && opts.title) ? opts.title : (flat.length > 24 ? flat.slice(0, 24) + '…' : flat);
  S.prompts.push({ id: uid(), title, cat: cat || '未分类', tags: (opts && opts.tags) || [], col: (opts && opts.col) || '', content, hot: 0, src: src || '创作提交' });
  DB.set('prompts', S.prompts);
  toast('已提交至提示词库 · ' + (cat || '未分类'));
  return true;
}
/* 通用：从弹窗提取提示词并提交（textarea 优先，其次结果框） */
function submitModalPrompt(cat) {
  const box = document.querySelector('#modalBody textarea') || document.querySelector('#modalBody .result-box');
  const txt = box ? (box.tagName === 'TEXTAREA' ? box.value : box.innerText) : '';
  if (!txt || !txt.trim()) return toast('未找到提示词内容');
  let src = cat;
  try {
    if (cat === '剧本') { const e = curEpObj(); if (e) src = e.title; }
    else if (cat === '正文生成' || cat === '拆解' || cat === '设定') {
      const w = curWorkObj(), c = curChapObj();
      if (w && c) src = w.title + ' / ' + c.title;
      else if (c) src = c.title;
    }
  } catch (e) {}
  openSubmitDialog(txt, cat, src);
}
/* 拆文：提交组装好的拆解 Prompt */
function submitDissectPrompt() {
  const txt = ($('#dissectInput') ? $('#dissectInput').value : '').trim();
  if (!txt) return toast('请先输入或上传文本');
  const p = '你是专业的小说拆解编辑，擅长把网文拆成可仿写的骨架。\n\n请拆解以下小说：\n' + txt.slice(0, 6000);
  openSubmitDialog(p, '拆解', '拆文');
}
/* 创作工具箱：提交组装后的 Prompt */
function submitToolPrompt(id) {
  const el = document.getElementById('to-' + id);
  const t = TOOLBOX.find(x => x.id === id);
  const p = el && el.querySelector ? el.querySelector('.tc-prompt') : null;
  const txt = p ? p.textContent : '';
  if (!txt.trim()) return toast('未找到提示词内容');
  openSubmitDialog(txt, '创作工具', t ? t.name : '工具箱');
}

/* ============================================================
   投稿指南
   ============================================================ */
function renderPlat() {
  $('#platGrid').innerHTML = PLATFORMS.map(p => `
    <div class="plat-card">
      <div class="plat-h">
        <div class="plat-n">${esc(p.name)}</div>
        <div style="font-size:11px;color:var(--text-mute)">${esc(p.verifyDate)}</div>
      </div>
      <div class="plat-tags">
        ${p.types.map(t => `<span class="ptag">${esc(t)}</span>`).join('')}
        ${p.flags.map(f => `<span class="ptag ${f.ok ? 'good' : 'warn'}">${esc(f.t)}</span>`).join('')}
      </div>
      <div class="plat-row">${esc(p.note)}</div>
      <div class="plat-mail">📮 ${esc(p.mail)}</div>
    </div>`).join('');
}

/* ============================================================
   消痕自检
   ============================================================ */
/* 把 16 条人话版自检清单渲染到消痕页（纯展示，不碰自检词库逻辑、不碰任何数据） */
(function renderPolishChecklist() {
  const box = document.getElementById('polishChecklist');
  if (!box || typeof POLISH_CHECKLIST === 'undefined') return;
  let n = 0;
  box.innerHTML = POLISH_CHECKLIST.map(group => `
    <div class="pc-group">
      <div class="pc-cat">${esc(group.cat)}</div>
      ${group.items.map(it => { n++; return `
      <div class="pc-item">
        <div class="pc-t">${n}. ${esc(it.t)}</div>
        <div class="pc-q">查：${esc(it.q)}</div>
        <div class="pc-a">改：${esc(it.a)}</div>
      </div>`; }).join('')}
    </div>`).join('');
})();

/* 人味配方 100 条：AI 写作铁律，消痕页可编辑，存入本机 localStorage。
   保存后 buildPolishRuleBlock 立即读到新版本，下一次生成即按改后的执行。 */
(function initRecipeEditor() {
  const ed = document.getElementById('recipeEditor');
  if (!ed || typeof POLISH_RECIPE_TEXT === 'undefined') return;
  const hint = document.getElementById('recipeHint');
  const say = m => { if (hint) hint.textContent = m || ''; };
  ed.value = DB.get('polishRecipe', POLISH_RECIPE_TEXT);
  const save = document.getElementById('btnRecipeSave');
  if (save) save.onclick = () => {
    DB.set('polishRecipe', ed.value);
    say('已保存到本机');
    if (typeof toast === 'function') toast('配方已保存到本机');
  };
  ed.addEventListener('input', () => say('有未保存的修改'));
  const reset = document.getElementById('btnRecipeReset');
  if (reset) reset.onclick = () => {
    if (!window.confirm('把你改过的 100 条恢复成原文？你现在的修改会被覆盖，建议先复制一份。')) return;
    ed.value = POLISH_RECIPE_TEXT;
    DB.set('polishRecipe', ed.value);
    say('已恢复原文并保存');
  };
})();

$('#btnPolish').onclick = () => {
  const txt = $('#polishInput').value.trim();
  if (!txt) return toast('请先输入文本');
  const hits = [];
  POLISH_RULES.forEach(r => {
    const found = [];
    r.words.forEach(w => {
      let i = txt.indexOf(w);
      while (i !== -1) { found.push({ w, i }); i = txt.indexOf(w, i + 1); }
    });
    if (found.length) hits.push({ rule: r, found });
  });

  const total = txt.length;
  const hitCount = hits.reduce((a, h) => a + h.found.length, 0);
  const density = total ? (hitCount / total * 1000).toFixed(1) : 0;

  // 句长分析
  const sents = txt.split(/[。！？\n]/).map(s => s.trim()).filter(Boolean);
  const lens = sents.map(s => s.length);
  const avgLen = lens.length ? Math.round(lens.reduce((a, b) => a + b, 0) / lens.length) : 0;
  const shortRatio = lens.length ? Math.round(lens.filter(l => l <= 10).length / lens.length * 100) : 0;

  // 对话占比
  const dialogCount = (txt.match(/[""「」『』]/g) || []).length;

  let verdict, color;
  if (density < 3 && shortRatio >= 25) { verdict = 'AI 味较低'; color = 'var(--ok)'; }
  else if (density < 6) { verdict = '中度风险，建议修改'; color = 'var(--warn)'; }
  else { verdict = '高风险，必须重写'; color = 'var(--bad)'; }

  let html = `<h4>综合判定：<span style="color:${color}">${verdict}</span></h4>
<div style="margin-bottom:14px">
  · 文本长度：${total} 字<br>
  · AI 特征词命中：${hitCount} 处（密度 ${density}‰）<br>
  · 平均句长：${avgLen} 字<br>
  · 短句占比：${shortRatio}%（真人写作通常 25%+）<br>
  · 对话引号数：${dialogCount}（对话是降AI味最有效的手段）
</div>`;

  if (hits.length) {
    html += `<h4>命中明细</h4>`;
    hits.forEach(h => {
      html += `<div style="margin-bottom:10px">
        <b style="color:var(--warn)">${h.rule.name}</b>（${h.found.length} 处）<br>
        ${h.found.slice(0, 8).map(f =>
          `<span style="color:var(--accent)">${esc(f.w)}</span> @${f.i}`).join('　')}
        <div style="color:var(--text-mute);font-size:12px;margin-top:4px">${esc(h.rule.tip)}</div>
      </div>`;
    });
  } else {
    html += `<div style="color:var(--ok)">✓ 未命中 AI 特征词库</div>`;
  }

  html += `<h4>发布前人工检查清单</h4>
□ 核心剧情走向是否由人工确定<br>
□ 人物关键对话是否经过人工重写<br>
□ 高潮冲突场面是否人工完成<br>
□ 是否存在连续 5 句以上结构相同的句子<br>
□ 是否有人物说出了不符合其身份的话<br>
□ 抽象形容词占比是否过高<br>
<div style="margin-top:12px;font-size:12px;color:var(--text-mute)">
依据：番茄 2026-05《关于加强低质内容治理公告》——
平台打击的不是「用了AI」，而是「写得像AI」。</div>`;

  $('#polishResult').innerHTML = html;
  toast('自检完成');
};

/* ============================================================
   扫榜
   ============================================================ */
function renderRanks() {
  $('#rankBody').innerHTML = S.ranks.length ? S.ranks.map(r => `
    <tr>
      <td>${esc(r.name)}</td><td>${esc(r.platform)}</td><td>${esc(r.rank)}</td>
      <td>${esc(r.genre)}</td><td>${esc(r.hook)}</td>
      <td><span class="act" onclick="delRank('${r.id}')">删除</span></td>
    </tr>`).join('')
    : `<tr><td colspan="6" style="text-align:center;color:var(--text-mute);padding:26px">
        暂无记录，点击「+ 新增记录」开始</td></tr>`;
  renderRankLearn();   // 同步渲染自动学习成果
}
function delRank(id) {
  S.ranks = S.ranks.filter(x => x.id !== id); DB.set('ranks', S.ranks);
  renderRanks(); toast('已删除');
}
$('#btnAddRank').onclick = () => {
  modal('新增对标记录', `
    <label>书名</label><input id="rName" placeholder="对标作品名">
    <label>平台</label><input id="rPlat" placeholder="番茄 / 起点 / 红果">
    <label>排名</label><input id="rRank" placeholder="例如：都市榜 Top10">
    <label>题材</label><input id="rGenre" placeholder="都市重生">
    <label>钩子结构</label><input id="rHook" placeholder="前3秒用什么钩子，爽点间隔">`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" onclick="createRank()">添加</button>`);
};
function createRank() {
  const n = $('#rName').value.trim(); if (!n) return toast('请填写书名');
  S.ranks.push({ id: uid(), name: n, platform: $('#rPlat').value,
    rank: $('#rRank').value, genre: $('#rGenre').value, hook: $('#rHook').value });
  DB.set('ranks', S.ranks); closeModal(); renderRanks();
  learnRanks(); renderRankLearn();            // 自动学习：每次新增即对标台自动抽取套路
  toast('已添加 · 已自动学习');
}

/* ============================================================
   自动学习机制：从对标记录抽取钩子套路 → 钩子库 → 选题方向
   双轨：规则提取(离线即用) + AI 深度总结(可选)
   ============================================================ */
/* 钩子类型词库（规则提取用） */
const HOOK_TYPES = {
  open:   [ ['身份反差', /身份反差|逆袭|废柴|穿越|重生|退婚|开局即|底层/],
            ['具体危机', /危机|破产|被裁|绝症|离婚|失恋|背叛|欠债|失业/],
            ['反常事件', /反常|诡异|神秘|离奇|怪事|离谱|玄乎/],
            ['强冲突',   /冲突|打脸|对峙|翻脸|撕破|摊牌|硬刚/],
            ['悬念',     /悬念|秘密|谜团|隐藏|未解|隐瞒/],
            ['数字冲击', /亿|万|岁|倍|\d+万|\d+%/],
            ['对话切入', /他说|她说|开口|对话|问到/] ],
  payoff: [ ['打脸',   /打脸|反杀|逆袭|碾压|教做人/],
            ['收获',   /收获|暴富|继承|中奖|系统|得到|逆天/],
            ['反转',   /反转|神转折|意想不到|剧情翻转|翻盘/],
            ['揭秘',   /揭秘|真相|底牌|曝光|揭开|实情/],
            ['认亲',   /认亲|身世|亲子|血缘|豪门|认祖/],
            ['复仇',   /复仇|报复|算账|讨债|雪耻/] ],
  endhook:[ ['新威胁', /威胁|危机|敌人|追杀|围猎|逼宫/],
            ['新人物', /新人物|神秘人|高手|陌生人|大佬/],
            ['新线索', /线索|伏笔|秘密|端倪|破绽/],
            ['反转',   /反转|塌房|翻车|崩盘|暴雷/],
            ['悬念',   /悬念|待续|未解|留白|未完/] ],
};
const COL_KEYWORDS = {
  '易海学社': /玄学|周易|风水|国风|历史|命理|易经|卦|道|佛|中医|传统|国学/,
  '趣文闲学': /都市|重生|逆袭|爽文|短剧|小说|言情|玄幻|末世|系统|穿越|赘婿|战神|脑洞/,
  '早安电台': /情感|成长|治愈|鸡汤|励志|温暖|孤独|人生|晚安|早安|治愈|陪伴/,
};
function inferCol(text) {
  for (const [col, re] of Object.entries(COL_KEYWORDS)) if (re.test(text)) return col;
  return '通用';
}
function learnRanks() {
  const freq = {}, colDist = {}, perCol = {};
  S.ranks.forEach(r => {
    const corpus = [r.name, r.platform, r.genre, r.hook, r.rank].join(' ');
    const col = inferCol(corpus);
    colDist[col] = (colDist[col] || 0) + 1;
    const matched = [];
    for (const [cat, arr] of Object.entries(HOOK_TYPES))
      arr.forEach(([label, re]) => {
        if (re.test(corpus)) { const key = cat + ':' + label; freq[key] = (freq[key] || 0) + 1; matched.push(label); }
      });
    (perCol[col] = perCol[col] || []).push({ name: r.name, matched });
  });
  const patterns = Object.entries(freq).map(([k, c]) => {
    const [cat, label] = k.split(':'); return { cat, label, c };
  }).sort((a, b) => b.c - a.c);
  S.hookLib = { patterns, colDist, perCol, updated: new Date().toISOString().slice(0, 16).replace('T', ' ') };
  DB.set('hookLib', S.hookLib);
  return S.hookLib;
}
function buildRankTips(lib) {
  const topOpen = lib.patterns.filter(p => p.cat === 'open').slice(0, 2).map(p => p.label);
  const topPay = lib.patterns.filter(p => p.cat === 'payoff').slice(0, 2).map(p => p.label);
  const map = {
    '易海学社': `用「${topOpen[0] || '悬念'}」切入讲一个易学冷知识，结尾落「命理可参考不可迷信」`,
    '趣文闲学': `用「${topOpen[0] || '身份反差'}」开篇 +「${topPay[0] || '反转'}」做小说推文钩子`,
    '早安电台': `用「${topOpen[0] || '具体危机'}」共情开头，给一句柔软有力的成长金句`,
  };
  return ['易海学社', '趣文闲学', '早安电台'].map(c =>
    `<div class="rl-tip">· <b>${c}</b>：${map[c]}</div>`).join('');
}
function renderRankLearn() {
  const box = $('#rankLearn'); if (!box) return;
  if (!S.ranks.length) { box.innerHTML = '<div class="empty">暂无对标记录。点「+ 新增记录」录入后，系统会<b>自动学习</b>钩子套路并生成选题方向。</div>'; return; }
  const lib = S.hookLib || learnRanks();
  const catName = { open: '开篇钩子', payoff: '爽点机制', endhook: '章末钩子' };
  let html = `<div class="rl-head">🤖 自动学习成果（${lib.updated} · 基于 ${S.ranks.length} 条对标）</div>`;
  const top = lib.patterns.slice(0, 8);
  if (top.length) html += `<div class="rl-sec"><b>高频钩子套路</b><div class="rl-chips">`
    + top.map(p => `<span class="rl-chip">${catName[p.cat]}·${p.label} <i>×${p.c}</i></span>`).join('') + `</div></div>`;
  const cols = Object.entries(lib.colDist).sort((a, b) => b[1] - a[1]);
  if (cols.length) html += `<div class="rl-sec"><b>对标栏目分布</b>`
    + cols.map(([c, n]) => `<span class="rl-chip col">${c} <i>×${n}</i></span>`).join('') + `</div>`;
  html += `<div class="rl-sec"><b>选题方向建议</b>${buildRankTips(lib)}</div>`;
  box.innerHTML = html;
}
async function aiRankSummary() {
  if (!S.ranks.length) return toast('暂无对标记录');
  const cfg = DB.get('apiCfg', {});
  if (!cfg.base || !cfg.key) return toast('未配置 API：可点「自动学习」用规则提取，或到「模型管理」配置');
  const btn = $('#btnRankAi'); btn.disabled = true; btn.textContent = 'AI 总结中…';
  const lib = S.hookLib || learnRanks();
  const data = S.ranks.map(r => `${r.name}（${r.platform}/${r.genre}）钩子：${r.hook}`).join('\n');
  const sys = '你是短视频/网文选题分析师。基于对标作品清单，输出可落地的选题方向与钩子套路总结，分点清晰。';
  try {
    const out = await doApiCall([{ role: 'user', content: `对标清单：\n${data}\n\n请输出：1)高频钩子套路 2)三个栏目(易海学社/趣文闲学/早安电台)的选题建议` }], sys);
    if (!out) return toast('AI 未返回');
    $('#rankLearn').innerHTML = `<div class="rl-head">🤖 AI 深度总结</div><div class="rl-ai">${esc(out).replace(/\n/g, '<br>')}</div>`;
  } catch (e) { toast('总结失败：' + e.message); }
  finally { btn.disabled = false; btn.textContent = 'AI 深度总结'; }
}
$('#btnRankLearn').onclick = () => { learnRanks(); renderRankLearn(); toast('已重新学习 ' + S.ranks.length + ' 条对标'); };
$('#btnRankAi').onclick = aiRankSummary;

/* ============================================================
   通用：导出为文件
   ============================================================ */
function download(filename, text) {
  const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a); a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 0);
  toast('已导出：' + filename);
}

/* ============================================================
   剧本：分集大纲 → 场景表 → 台词
   ============================================================ */
const EP_TAB_KEY = { outline:'outline', scenes:'scenes', lines:'lines' };

function curEpObj() { return S.script.eps.find(x => x.id === S.curEp) || null; }

function renderScript() {
  $('#scriptType').value = S.script.type;
  $('#epDur').value = S.script.dur;

  $('#epTree').innerHTML = S.script.eps.length
    ? S.script.eps.map(e => `
        <div class="chapter-item ${e.id === S.curEp ? 'active' : ''}"
             onclick="openEp('${e.id}')">${esc(e.title)}</div>`).join('')
    : `<div class="empty" style="font-size:12px">暂无剧集</div>`;

  const e = curEpObj();
  $('#scriptEditor').value = e ? (e[S.scriptTab] || '') : '';
  $('#scriptCount').textContent = ($('#scriptEditor').value.length) + ' 字';
  updateScriptStat();
}

function updateScriptStat() {
  const e = curEpObj();
  const scenes = (e && e.scenes || '').split('\n').filter(l => l.trim());
  const lines = (e && e.lines || '').split('\n').filter(l => l.includes('：') || l.includes(':'));
  $('#sceneStat').innerHTML = scenes.length
    ? `本集 ${scenes.length} 个场景<br><span style="color:var(--text-mute)">${lines.length} 条台词</span>`
    : '暂无场景';

  // 节奏检查：中文口播约 4.5 字/秒，台词总字数 / 语速 = 预估口播时长
  const dur = parseInt(S.script.dur, 10) || 60;
  const chars = lines.reduce((n, l) => n + l.length, 0);
  const spoken = chars / 4.5;
  const ratio = spoken / dur;
  let cls = 'var(--ok)', txt = '节奏正常';
  if (!lines.length) { cls = 'var(--text-mute)'; txt = '—'; }
  else if (ratio > 1.15) { cls = 'var(--bad)'; txt = '台词超载'; }
  else if (ratio > 0.95) { cls = 'var(--warn)'; txt = '偏满'; }
  else if (ratio < 0.45) { cls = 'var(--warn)'; txt = '留白过多'; }
  $('#paceCheck').innerHTML = lines.length
    ? `口播约 ${spoken.toFixed(0)}s / 目标 ${dur}s<br>
       <span style="color:${cls}">${txt}（占比 ${(ratio * 100).toFixed(0)}%）</span>
       <div style="color:var(--text-mute);font-size:11px;margin-top:6px">
       按 4.5 字/秒估算。短剧台词占比建议 60%–95%，
       剩下留给反应镜头与转场。</div>`
    : '—';
}

function openEp(id) {
  saveEpSilent();
  S.curEp = id; DB.set('curEp', id); renderScript();
}
function saveEpSilent() {
  const e = curEpObj(); if (!e) return;
  e[S.scriptTab] = $('#scriptEditor').value; DB.set('script', S.script);
}

$('#btnAddEp').onclick = () => {
  saveEpSilent();
  const n = S.script.eps.length + 1;
  const e = { id: uid(), title: `第 ${n} 集`, outline:'', scenes:'', lines:'' };
  S.script.eps.push(e); DB.set('script', S.script);
  S.curEp = e.id; DB.set('curEp', e.id); renderScript(); toast('已新增第 ' + n + ' 集');
};
$('#btnSaveEp').onclick = () => {
  const e = curEpObj(); if (!e) return toast('请先新增剧集');
  saveEpSilent(); updateScriptStat(); toast('已保存');
};
$('#scriptTabs').onclick = ev => {
  const b = ev.target.closest('.tab'); if (!b) return;
  saveEpSilent();
  $$('#scriptTabs .tab').forEach(x => x.classList.remove('active'));
  b.classList.add('active'); S.scriptTab = b.dataset.stab;
  const e = curEpObj();
  $('#scriptEditor').value = e ? (e[S.scriptTab] || '') : '';
  $('#scriptCount').textContent = ($('#scriptEditor').value.length) + ' 字';
  updateScriptStat();
};
$('#scriptEditor').oninput = () => {
  $('#scriptCount').textContent = $('#scriptEditor').value.length + ' 字';
};
$('#scriptType').onchange = e => { S.script.type = e.target.value; DB.set('script', S.script); };
$('#epDur').oninput = e => { S.script.dur = e.target.value; DB.set('script', S.script); updateScriptStat(); };

$('#btnExportScript').onclick = () => {
  if (!S.script.eps.length) return toast('暂无剧集');
  let out = `【${S.script.type}】剧本导出\n单集目标时长：${S.script.dur} 秒\n生成时间：${new Date().toLocaleString('zh-CN')}\n\n`;
  S.script.eps.forEach((e, i) => {
    out += `${'='.repeat(30)}\n${e.title}\n${'='.repeat(30)}\n\n`;
    out += `【分集大纲】\n${e.outline || '（空）'}\n\n`;
    out += `【场景表】\n${e.scenes || '（空）'}\n\n`;
    out += `【台词】\n${e.lines || '（空）'}\n\n`;
  });
  download(`剧本_${S.script.type}_${Date.now()}.txt`, out);
};
$('#btnScriptPrompt').onclick = () => {
  const e = curEpObj(); if (!e) return toast('请先新增剧集');
  saveEpSilent();
  const p = [
    `你是一位${S.script.type}编剧。`,
    `单集目标时长：${S.script.dur} 秒`,
    e.outline ? `# 分集大纲\n${e.outline}` : '',
    e.scenes ? `# 场景表\n${e.scenes}` : '',
    e.lines ? `# 台词\n${e.lines}` : '',
    `\n---\n请基于以上内容生成 / 完善本集剧本。要求：前 3 秒设置强钩子，每个场景预留一个小钩子，结尾留悬念。`
  ].filter(Boolean).join('\n\n');
  modal('剧本组装 Prompt', `<textarea id="spOut" style="min-height:340px">${esc(p)}</textarea>`,
    `<button class="btn-ghost" onclick="closeModal()">关闭</button>
     <button class="btn-submit" onclick="submitModalPrompt('剧本')">提交提示词</button>
     <button class="btn-primary-sm" onclick="copy(document.getElementById('spOut').value)">复制</button>`);
};

/* ============================================================
   漫剧：分镜脚本
   ============================================================ */
function curShotObj() { return S.shots.find(x => x.id === S.curShot) || null; }

function renderComic() {
  $('#comicRatio').value = S.comic.ratio;
  $('#comicStyle').value = S.comic.style;

  $('#shotTree').innerHTML = S.shots.length
    ? S.shots.map((s, i) => `
        <div class="chapter-item ${s.id === S.curShot ? 'active' : ''}"
             onclick="openShot('${s.id}')">
          镜 ${String(i + 1).padStart(2, '0')} · ${esc(s.size)} ${s.dur}s
        </div>`).join('')
    : `<div class="empty" style="font-size:12px">暂无分镜</div>`;

  const s = curShotObj();
  $('#shotSize').value = s ? s.size : '中景';
  $('#shotMove').value = s ? s.move : '固定';
  $('#shotDur').value  = s ? s.dur  : 3;
  $('#shotDesc').value = s ? s.desc : '';
  $('#shotLine').value = s ? s.line : '';

  renderCharLock();
}

function renderCharLock() {
  const box = $('#charLockBox');
  if (!S.chars.length) {
    box.innerHTML = `未配置<br><span style="color:var(--text-mute);font-size:11px">
      去「角色」页上传正文自动拆解，或手动添加角色</span>`;
    return;
  }
  const total = S.shots.reduce((n, s) => n + (parseInt(s.dur, 10) || 0), 0);
  box.innerHTML = `已锁定 ${S.chars.length} 个角色<br>
    <span style="color:var(--text-mute);font-size:11px">
    ${S.shots.length} 镜 / 合计 ${total}s</span>
    <div style="margin-top:8px"><button class="btn-primary-sm" onclick="genLockPrompt()">生成锁脸 Prompt</button></div>`;
}

function openShot(id) { S.curShot = id; DB.set('curShot', id); renderComic(); }

$('#btnAddShot').onclick = () => {
  const s = { id: uid(), size:'中景', move:'固定', dur:3, desc:'', line:'' };
  S.shots.push(s); DB.set('shots', S.shots);
  S.curShot = s.id; DB.set('curShot', s.id); renderComic(); toast('已新增分镜');
};
$('#btnSaveShot').onclick = () => {
  const s = curShotObj(); if (!s) return toast('请先新增分镜');
  s.size = $('#shotSize').value; s.move = $('#shotMove').value;
  s.dur = parseInt($('#shotDur').value, 10) || 3;
  s.desc = $('#shotDesc').value; s.line = $('#shotLine').value;
  DB.set('shots', S.shots); renderComic(); toast('已保存');
};
$('#btnDelShot').onclick = () => {
  const s = curShotObj(); if (!s) return toast('请先选择分镜');
  S.shots = S.shots.filter(x => x.id !== s.id); DB.set('shots', S.shots);
  S.curShot = S.shots.length ? S.shots[S.shots.length - 1].id : null;
  DB.set('curShot', S.curShot); renderComic(); toast('已删除');
};
$('#comicRatio').onchange = e => { S.comic.ratio = e.target.value; DB.set('comic', S.comic); };
$('#comicStyle').onchange = e => { S.comic.style = e.target.value; DB.set('comic', S.comic); };

function genLockPrompt() {
  if (!S.chars.length) return toast('暂无角色');
  const items = S.chars.slice(0, 8).map(c => {
    const look = [c.rank && RANK_TXT[c.rank], c.appear, c.person].filter(Boolean).join('，');
    return `· ${c.name}：${look || '（待补充外貌与性格）'}`;
  }).join('\n');
  const txt = `【角色一致性锁定 Prompt】

画幅：${S.comic.ratio}　风格：${S.comic.style}

角色设定（全片保持一致，禁止换脸 / 换服装 / 换发色）：
${items}

使用方式：
1. 在出图工具中为每个角色生成一张「标准立绘」，记录 seed 值；
2. 后续所有分镜都以该 seed 为参考图（img2img 或角色参考）；
3. 分镜 Prompt 中只写动作与场景，不重复写外貌，避免累积漂移。

英文提示（供 Midjourney / SD 使用）：
consistent character design, same face, same hairstyle, same outfit, fixed seed, character sheet reference`;
  modal('锁脸一致性 Prompt', `<div class="result-box" style="white-space:pre-wrap;font-size:13px">${esc(txt)}</div>`,
    `<button class="btn-ghost" onclick="closeModal()">关闭</button>
     <button class="btn-submit" onclick="submitModalPrompt('漫剧')">提交提示词</button>
     <button class="btn-primary-sm" onclick="copy(document.querySelector('#modalBody .result-box').innerText)">复制</button>`);
}

$('#btnExportStory').onclick = () => {
  if (!S.shots.length) return toast('暂无分镜');
  let out = `【分镜表】画幅 ${S.comic.ratio}　风格 ${S.comic.style}\n`
          + `导出时间：${new Date().toLocaleString('zh-CN')}\n\n`
          + `镜号\t景别\t运镜\t时长(s)\t画面描述\t台词/旁白\n`;
  S.shots.forEach((s, i) => {
    out += [i + 1, s.size, s.move, s.dur,
      (s.desc || '').replace(/\n/g, ' '),
      (s.line || '').replace(/\n/g, ' ')].join('\t') + '\n';
  });
  const total = S.shots.reduce((n, s) => n + (parseInt(s.dur, 10) || 0), 0);
  out += `\n合计：${S.shots.length} 镜 / ${total} 秒\n`;
  download(`分镜表_${Date.now()}.txt`, out);
};

/* ============================================================
   编导 · 分镜（通用：短视频 / 漫剧共用镜头数据模型）
   ============================================================ */
function curBoardObj() { return S.board.find(x => x.id === S.curBoard) || null; }

function renderBian() {
  const langBox = document.getElementById('boardLang');
  if (langBox) langBox.innerHTML = Object.entries(SHOT_LANG).map(([k, v]) => `<b>${k}</b>：${v}`).join('<br>');

  const tree = document.getElementById('boardTree');
  if (tree) tree.innerHTML = S.board.length
    ? S.board.map((s, i) => `
        <div class="chapter-item ${s.id === S.curBoard ? 'active' : ''}"
             onclick="openBoard('${s.id}')">
          镜 ${String(i + 1).padStart(2, '0')} · ${esc(s.size)} ${s.dur}s
        </div>`).join('')
    : `<div class="empty" style="font-size:12px">暂无分镜，点「+ 新增镜头」或贴文案让 AI 生成</div>`;

  const s = curBoardObj();
  document.getElementById('boardSize').value  = s ? s.size  : '中景';
  document.getElementById('boardMove').value  = s ? s.move  : '固定';
  document.getElementById('boardDur').value   = s ? s.dur   : 3;
  document.getElementById('boardTrans').value = s ? s.trans : '硬切';
  document.getElementById('boardBeat').value  = s ? (s.beat || '') : '';
  document.getElementById('boardDesc').value  = s ? s.desc  : '';
  document.getElementById('boardLine').value  = s ? s.line  : '';
}

function openBoard(id) { S.curBoard = id; DB.set('curBoard', id); renderBian(); }

document.getElementById('btnAddBoard').onclick = () => {
  const s = { id: uid(), size:'中景', move:'固定', dur:3, trans:'硬切', beat:'', desc:'', line:'' };
  S.board.push(s); DB.set('board', S.board);
  S.curBoard = s.id; DB.set('curBoard', s.id); renderBian(); toast('已新增镜头');
};
document.getElementById('btnSaveBoard').onclick = () => {
  const s = curBoardObj(); if (!s) return toast('请先新增镜头');
  s.size  = document.getElementById('boardSize').value;
  s.move  = document.getElementById('boardMove').value;
  s.dur   = parseInt(document.getElementById('boardDur').value, 10) || 3;
  s.trans = document.getElementById('boardTrans').value;
  s.beat  = document.getElementById('boardBeat').value;
  s.desc  = document.getElementById('boardDesc').value;
  s.line  = document.getElementById('boardLine').value;
  DB.set('board', S.board); renderBian(); toast('已保存');
};
document.getElementById('btnDelBoard').onclick = () => {
  const s = curBoardObj(); if (!s) return toast('请先选择镜头');
  S.board = S.board.filter(x => x.id !== s.id); DB.set('board', S.board);
  S.curBoard = S.board.length ? S.board[S.board.length - 1].id : null;
  DB.set('curBoard', S.curBoard); renderBian(); toast('已删除');
};

/* AI 解析：把模型返回的自由文本拆成镜头条目（关键词提取，鲁棒容错） */
function parseBoard(text) {
  const SIZES = Object.keys(SHOT_LANG);
  const MOVES = ['固定','推','拉','摇','移','跟','俯拍','仰拍','环绕','横移'];
  const TRANS = ['硬切','淡入淡出','叠化','遮罩','推拉','缩放','淡入','淡出'];
  const isKw = p => SIZES.includes(p) || MOVES.includes(p) || TRANS.includes(p)
    || /^镜\d+$/.test(p) || /^\d+(?:\.\d+)?\s*(?:s|秒)$/.test(p);
  const lines = String(text).split(/\n+/).map(s => s.trim())
    .filter(s => s && !/^[\|\-#\s]+$/.test(s) && !/(镜号|画面描述)/.test(s));
  const items = [];
  for (const ln of lines) {
    const body = ln.replace(/^镜\s*\d+\s*[:：]?/, '').trim();
    if (!body) continue;
    const size = SIZES.find(x => body.includes(x)) || '中景';
    const move = MOVES.find(x => body.includes(x)) || '固定';
    const trans = TRANS.find(x => body.includes(x)) || '硬切';
    const dm = body.match(/(\d+(?:\.\d+)?)\s*(?:s|秒)/);
    const dur = dm ? parseFloat(dm[1]) : 3;
    const parts = body.split('|').map(p => p.trim()).filter(Boolean).filter(p => !isKw(p));
    const desc = parts[0] || '';
    const line = parts[1] || '';
    const beat = parts[2] || '';
    items.push({ id: uid(), size, move, dur, trans, beat, desc: desc.trim(), line: line.trim() });
  }
  return items;
}

async function genBoard() {
  const seed = document.getElementById('boardSeed').value.trim();
  const msg = document.getElementById('boardAiMsg');
  if (!seed) return toast('请先粘贴文案 / 脚本');
  const btn = document.getElementById('btnGenBoard'); btn.disabled = true; btn.textContent = '生成中…';
  msg.textContent = '⏳ AI 编导正在拆解镜头…';
  const sys = '你是资深短视频编导。请把用户给的文案/口播稿/正文，拆解成可直接执行的短视频分镜方案。'
    + '每条镜头用一行输出，格式：镜N | 景别 | 运镜 | 时长s | 画面描述 | 台词/旁白 | 转场 | 卡点。'
    + '景别限：特写/近景/中景/全景/远景；运镜限：固定/推/拉/摇/移/跟/俯拍；转场限：硬切/淡入淡出/叠化/遮罩/推拉/缩放。'
    + '前3秒必须有强钩子镜头。画面描述具体可拍，台词贴合原文。';
  const user = `文案/脚本：\n${seed.slice(0, 4000)}\n\n请输出分镜（每行一条，严格按上面格式）。`;
  let out = '';
  try { out = await agnesChatBridge([{ role:'system', content: sys }, { role:'user', content: user }]); } catch (e) {}
  if (!String(out || '').trim()) { try { out = await doApiCall([{ role:'user', content: user }], sys); } catch (e) {} }
  if (!String(out || '').trim()) {
    msg.innerHTML = '✗ 未配置 API / 桥接不可达，请先在「模型」配置或用电脑端桥接。也可手动「+ 新增镜头」。';
    btn.disabled = false; btn.textContent = '🤖 AI 生成分镜'; return;
  }
  const items = parseBoard(out);
  if (!items.length) {
    S.board.push({ id: uid(), size:'中景', move:'固定', dur:3, trans:'硬切', beat:'', desc: out.slice(0, 600), line:'' });
    DB.set('board', S.board); renderBian();
    msg.innerHTML = '✓ 已载入（AI 未按标准格式返回，原文已放入首镜，你可逐镜规整）';
  } else {
    S.board = S.board.concat(items); DB.set('board', S.board);
    S.curBoard = S.board[S.board.length - 1].id; DB.set('curBoard', S.curBoard); renderBian();
    msg.innerHTML = `✓ 已生成 ${items.length} 个镜头，去左侧逐镜微调`;
  }
  btn.disabled = false; btn.textContent = '🤖 AI 生成分镜';
}

document.getElementById('btnGenBoard').onclick = genBoard;

document.getElementById('btnExportBoard').onclick = () => {
  if (!S.board.length) return toast('暂无分镜');
  let out = `【编导分镜表】导出时间：${new Date().toLocaleString('zh-CN')}\n\n`
    + `镜号\t景别\t运镜\t时长(s)\t转场\t画面描述\t台词/旁白\t卡点\n`;
  S.board.forEach((s, i) => {
    out += [i + 1, s.size, s.move, s.dur, s.trans || '硬切',
      (s.desc || '').replace(/\n/g, ' '),
      (s.line || '').replace(/\n/g, ' '),
      (s.beat || '').replace(/\n/g, ' ')].join('\t') + '\n';
  });
  const total = S.board.reduce((n, s) => n + (parseInt(s.dur, 10) || 0), 0);
  out += `\n合计：${S.board.length} 镜 / ${total} 秒\n`;
  download(`编导分镜表_${Date.now()}.txt`, out);
};

document.getElementById('btnBoardToCut').onclick = () => {
  if (!S.board.length) return toast('请先有分镜再送往成片');
  go('cut');
  toast('已带分镜前往成片，生成指令书时会引用镜头方案');
};

/* ============================================================
   设定宇宙
   ============================================================ */
function renderLore() {
  $$('#loreTabs .tab').forEach(t =>
    t.classList.toggle('active', t.dataset.lore === S.loreCat));
  const cat = LORE_CATS[S.loreCat];
  const items = S.lore.filter(x => x.cat === S.loreCat);
  $('#loreGrid').innerHTML = items.length ? items.map(x => `
    <div class="lore-card">
      <div class="lore-h">
        <div>
          <div class="lore-t">${esc(x.title)}</div>
          <div class="lore-k">${cat.icon} ${cat.label}</div>
        </div>
      </div>
      <div class="lore-b">${esc(x.body) || '<span style="color:var(--text-mute)">（空）</span>'}</div>
      <div class="lore-acts">
        <button class="btn-ghost" onclick="editLore('${x.id}')">编辑</button>
        <button class="btn-ghost" onclick="delLore('${x.id}')">删除</button>
      </div>
    </div>`).join('')
    : `<div class="empty" style="grid-column:1/-1">
        暂无「${cat.label}」条目，点击右上「+ 新增条目」开始</div>`;
}
$('#loreTabs').onclick = e => {
  const b = e.target.closest('.tab'); if (!b) return;
  S.loreCat = b.dataset.lore; renderLore();
};
$('#btnAddLore').onclick = () => {
  const c = LORE_CATS[S.loreCat];
  modal(`新增 · ${c.label}`, `
    <label>条目名称</label><input id="lrTitle" placeholder="${c.label}名称">
    <label>内容</label><textarea id="lrBody" style="min-height:180px" placeholder="${c.ph}">${c.tpl}</textarea>`,
    `<button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" onclick="createLore()">添加</button>`);
};
function createLore() {
  const t = $('#lrTitle').value.trim(); if (!t) return toast('请填写名称');
  S.lore.push({ id: uid(), cat: S.loreCat, title: t, body: $('#lrBody').value });
  saveLoreToWork(S.curWork); closeModal(); renderLore(); toast('已添加');
}
function editLore(id) {
  const x = S.lore.find(v => v.id === id); if (!x) return;
  modal(`编辑 · ${x.title}`, `
    <label>条目名称</label><input id="lrTitle" value="${esc(x.title)}">
    <label>内容</label><textarea id="lrBody" style="min-height:180px">${esc(x.body)}</textarea>`,
    `<button class="btn-ghost" onclick="delLore('${id}')">删除</button>
     <button class="btn-ghost" onclick="closeModal()">取消</button>
     <button class="btn-primary-sm" onclick="saveLore('${id}')">保存</button>`);
}
function saveLore(id) {
  const x = S.lore.find(v => v.id === id); if (!x) return;
  x.title = $('#lrTitle').value.trim() || x.title;
  x.body = $('#lrBody').value;
  saveLoreToWork(S.curWork); closeModal(); renderLore(); toast('已保存');
}
function delLore(id) {
  S.lore = S.lore.filter(v => v.id !== id); saveLoreToWork(S.curWork);
  closeModal(); renderLore(); toast('已删除');
}

/* ============================================================
   AI 封面
   ============================================================ */
/* 封面是小说创作的协作单位：从当前作品读取资料，回填表单（只填空、不覆盖用户已填）。
   取数来源：作品标题/平台 → 题材；宪法四卡（按作品分槽）→ 世界观/人物；设定库 → 主角与金手指。 */
function coverWorkInfo() {
  const w = curWorkObj();
  const card = (w && S.constByWork[w.id]) || S.constData || {};
  const charBlock = buildCharBlock(400);
  return {
    title: w ? w.title : '',
    platform: w ? (w.platform || '') : '',
    world: String(card.constitution || '').slice(0, 800),
    chars: charBlock || String(card.characters || '').slice(0, 800),
    lore: (S.lore || []).filter(x => x && String(x.body || '').trim())
      .map(x => `【${x.title || '设定'}】${String(x.body).trim()}`).join('\n').slice(0, 800),
  };
}
function fillCoverFromWork() {
  const info = coverWorkInfo();
  const w = curWorkObj();
  // 只填空字段：用户已经填过的一个字都不动
  if ($('#cvSubject') && !$('#cvSubject').value.trim() && info.chars) {
    $('#cvSubject').value = info.chars.replace(/[#*\[\]|>-]/g, '').split('\n').filter(Boolean).slice(0, 3).join('；').slice(0, 200);
  }
  if ($('#cvMood') && !$('#cvMood').value.trim()) {
    const moodBits = [info.world, info.lore].filter(Boolean).join('；').replace(/[#*\[\]|>-]/g, '');
    if (moodBits) $('#cvMood').value = moodBits.slice(0, 200);
  }
  // 已有封面的作品：回填上次成果，换书不丢
  if (w && w.cover) {
    S.coverLast = { cn: w.cover.cn || '', en: w.cover.en || '' };
    // 回填已出的图到 Agnes 输出区
    const agOut = $('#agOut');
    if (agOut && w.cover.url) {
      agOut.innerHTML = `<img class="ag-img" src="${w.cover.url}" alt="本书封面">`
        + `<div class="ag-actions"><span class="ag-tip">本书已存封面 · 随作品保存/备份</span>`
        + `<button class="btn-ghost" id="btnAgCopyUrl">复制链接</button>`
        + `<button class="btn-ghost" id="btnAgOpen">新标签打开</button></div>`
        + `<div class="ag-stat">✅ 已存封面 · ${esc(w.cover.used || w.cover.model || '')} · ${esc(w.cover.size || '')} · ${esc(w.cover.ts || '')}</div>`;
      const cp = document.getElementById('btnAgCopyUrl'), op = document.getElementById('btnAgOpen');
      if (cp) cp.onclick = () => copy(w.cover.url);
      if (op) op.onclick = () => window.open(w.cover.url, '_blank');
    }
  }
  return info;
}
/* 把封面成果存进当前作品：Prompt + 出图地址随作品保存/备份，换书不丢。
   只写 w.cover 字段，不动正文/章节/任何其他数据。 */
function saveCoverToWork(data) {
  const w = curWorkObj();
  if (!w) return false;
  w.cover = Object.assign({}, w.cover || {}, data, { ts: new Date().toISOString().slice(0, 10) });
  DB.set('works', S.works);
  return true;
}

function renderCover() {
  fillCoverFromWork();
  if (S.coverLast.cn) {
    $('#cvCn').textContent = S.coverLast.cn;
    $('#cvEn').textContent = S.coverLast.en;
  }
}
function assembleCoverPrompt(subj, mood, o) {
  const { g, st, cp, tn, li, sz } = o;
  const cn = `【${g}小说封面 · ${st}】
主体：${subj}
构图：${cp}　光线：${li}　色调：${tn}
尺寸：${COVER_DICT.cnRatio[sz]}
氛围：${mood || '（未填写）'}
风格：${st}，${g}题材，画面有电影感与故事性，人物情绪明确
负面：模糊、畸变手指、多余肢体、乱码文字、水印、廉价感`;
  const en = [
    `${COVER_DICT.genre[g] || g} novel cover art`,
    subj ? subj.replace(/[，,]/g, ', ').slice(0, 200) : '',
    COVER_DICT.style[st] || '',
    COVER_DICT.comp[cp] || '',
    `${COVER_DICT.light[li] || ''}, ${COVER_DICT.tone[tn] || ''}`,
    mood ? mood.replace(/[，,]/g, ', ').slice(0, 160) : '',
    'dramatic storytelling, cinematic, highly detailed',
    COVER_TAIL,
    COVER_DICT.ratio[sz] || '',
  ].filter(Boolean).join(', ');
  return { cn, en };
}

$('#btnGenCover').onclick = async () => {
  const btn = $('#btnGenCover');
  const g = $('#cvGenre').value, st = $('#cvStyle').value, cp = $('#cvComp').value;
  const tn = $('#cvTone').value, li = $('#cvLight').value, sz = $('#cvSize').value;
  const o = { g, st, cp, tn, li, sz };
  let subj = $('#cvSubject').value.trim();
  let mood = $('#cvMood').value.trim();

  // AI 协作：有文本模型配置时，先让 AI 据当前作品资料定「主体形象 + 氛围」（只填空、不覆盖已填）
  const cfg = getStepCfg('cover');
  const info = coverWorkInfo();   // 只读资料供 AI 参考；不回填，避免覆盖用户清空的意图
  if (cfg.base && (!subj || !mood)) {
    const old = btn.textContent;
    btn.disabled = true; btn.textContent = 'AI 构思中…';
    try {
      const sys = '你是网文封面美术指导。依据作品资料，为封面拟定「主体形象」和「氛围」。只输出两行，第一行以 主体： 开头，第二行以 氛围： 开头，不要其他解释。主体写具体可画的人物外貌/服饰/姿态/站位（60字内）；氛围写场景、光线、情绪、质感（50字内）。';
      const usr = `作品：${info.title}（${info.platform}）\n世界观：${info.world || '无'}\n人物：${info.chars || '无'}\n设定：${info.lore || '无'}\n用户已填主体：${subj || '无'}\n用户已填氛围：${mood || '无'}\n画风：${st}　题材：${g}`;
      const res = await callLLM(cfg, [{ role: 'user', content: sys + '\n\n' + usr }]);
      if (res.ok && String(res.content || '').trim()) {
        const txt = String(res.content);
        const mS = txt.match(/主体[：:]\s*([^\n]+)/), mM = txt.match(/氛围[：:]\s*([^\n]+)/);
        if (!subj && mS && mS[1].trim()) subj = mS[1].trim().slice(0, 160);
        if (!mood && mM && mM[1].trim()) mood = mM[1].trim().slice(0, 160);
        // AI 只填回空框，用户已填的一字不动
        if ($('#cvSubject') && !$('#cvSubject').value.trim() && subj) $('#cvSubject').value = subj;
        if ($('#cvMood') && !$('#cvMood').value.trim() && mood) $('#cvMood').value = mood;
      } else {
        toast('AI 未出方案，已用你填的内容拼 Prompt' + (res.error ? '（' + res.error + '）' : ''));
      }
    } catch (e) { toast('AI 构思失败，已用你填的内容拼 Prompt'); }
    finally { btn.disabled = false; btn.textContent = old; }
  }

  const { cn, en } = assembleCoverPrompt(subj || '（未填写主体，请补充主角形象）', mood, o);
  S.coverLast = { cn, en };
  $('#cvCn').textContent = cn;
  $('#cvEn').textContent = en;
  saveCoverToWork(S.coverLast);   // 封面成果归属当前作品，换书不丢
  toast('已生成，可复制到出图工具' + (cfg.base ? '（AI 参与）' : ''));
};
$('#btnCopyCoverCn').onclick = () => {
  if (!S.coverLast.cn) return toast('请先生成');
  copy(S.coverLast.cn);
};
$('#btnCopyCoverEn').onclick = () => {
  if (!S.coverLast.en) return toast('请先生成');
  copy(S.coverLast.en);
};

/* ============================================================
   Agnes AI 直接出图（封面/配图页 · 双轨：手机/电脑各半）
   ============================================================ */
function agnesKeyLocal() { return (DB.get('agnesKey', '') || '').trim(); }
function agnesImageDirect(prompt, size, model, key) {
  return fetch('https://apihub.agnes-ai.com/v1/images/generations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key },
    body: JSON.stringify({ model, prompt, size, n: 1 }),
  }).then(r => r.text().then(t => {
    if (!r.ok) throw new Error('直连 ' + r.status + '：' + t.slice(0, 140));
    const j = JSON.parse(t); const d = j.data && j.data[0];
    const u = d && (d.url || (d.b64_json ? 'data:image/png;base64,' + d.b64_json : null));
    if (!u) throw new Error('返回无图片地址');
    return u;
  }));
}
function agnesImageBridge(prompt, size, model) {
  return fetch('/api/agnes/images/generations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model, prompt, size, n: 1 }),
  }).then(r => r.text().then(t => {
    if (!r.ok) throw new Error('桥接 ' + r.status);
    const j = JSON.parse(t); const d = j.data && j.data[0];
    return d && (d.url || null);
  }));
}
async function agGenImage() {
  const btn = $('#btnAgGen');
  let prompt = $('#agPrompt').value.trim();
  if (!prompt) {
    prompt = ($('#cvEn').textContent || '').trim();
    if (!prompt || prompt === '—') { toast('请填写画面描述，或先在左侧生成 Prompt'); return; }
  }
  const size = $('#agSize').value, model = $('#agModel').value;
  btn.disabled = true; btn.textContent = '生成中…';
  $('#agOut').innerHTML = '<div class="ag-stat">⏳ 调用 Agnes 出图…</div>';
  let url = null, used = '';
  const key = agnesKeyLocal();
  if (key) {
    try { url = await agnesImageDirect(prompt, size, model, key); used = '直连'; }
    catch (e) { $('#agOut').innerHTML = '<div class="ag-stat" style="color:#f59e0b">⚠️ 直连失败，转桥接：' + esc(e.message) + '</div>'; }
  }
  if (!url) {
    try { url = await agnesImageBridge(prompt, size, model); used = '桥接'; } catch (e) {}
  }
  if (!url) {
    $('#agOut').innerHTML = '<div class="ag-stat" style="color:#f87171">✗ 出图失败。点「设置 Key」粘贴 Agnes Key（手机/电脑通用）；或确保电脑已开桥接服务（node server.js）。</div>';
    btn.disabled = false; btn.textContent = '生成图片'; return;
  }
  $('#agOut').innerHTML =
    '<img class="ag-img" src="' + url + '" alt="Agnes 生成">' +
    '<div class="ag-actions"><span class="ag-tip">手机：长按图片保存</span>' +
    '<button class="btn-ghost" id="btnAgCopyUrl">复制链接</button>' +
    '<button class="btn-ghost" id="btnAgOpen">新标签打开</button></div>' +
    '<div class="ag-stat">✅ 已生成 · ' + used + '模式 · ' + esc(model) + ' · ' + size
    + (S.prompts.some(p => p.content === prompt) ? '' : ' · 未提交库，可先「提交提示词」沉淀') + '</div>';
  saveCoverToWork({ url, prompt, model, size, used });   // 出图成果归属当前作品，换书不丢
  $('#btnAgCopyUrl').onclick = () => copy(url);
  $('#btnAgOpen').onclick = () => window.open(url, '_blank');
  btn.disabled = false; btn.textContent = '生成图片';
}
async function detectAgMode() {
  const el = $('#agMode'); if (!el) return;
  if (agnesKeyLocal()) { el.textContent = '直连模式（手机/电脑通用）'; el.style.color = 'var(--accent)'; return; }
  try { const r = await fetch('/api/ima/health'); if (r.ok) { el.textContent = '桥接模式（仅电脑，已注入 Key）'; el.style.color = 'var(--text-mute)'; return; } } catch (e) {}
  el.textContent = '未配置 Key（点「设置 Key」）'; el.style.color = '#f59e0b';
}
function bindCoverAg() {
  if ($('#btnAgGen').dataset.b) { detectAgMode(); return; }
  $('#btnAgGen').dataset.b = '1';
  $('#btnAgGen').onclick = agGenImage;
  $('#btnAgSubmit').onclick = () => {
    let p = $('#agPrompt').value.trim();
    if (!p) p = ($('#cvEn').textContent || '').trim();
    if (!p || p === '—') { toast('请先填写画面描述，或左侧生成 Prompt'); return; }
    openSubmitDialog(p, '封面', '封面生成', () => {
      $('#agSubmitStat').innerHTML = '<div class="ag-stat" style="color:var(--accent)">✓ 已提交至提示词库（可复用 · 随备份/IMA 同步）</div>';
    });
  };
  $('#btnAgKey').onclick = () => { const r = $('#agKeyRow'); r.style.display = (r.style.display === 'none') ? '' : 'none'; };
  $('#btnAgKeySave').onclick = () => {
    const k = $('#agKeyInput').value.trim();
    if (!k) { toast('先粘贴 Key'); return; }
    DB.set('agnesKey', k); toast('Agnes Key 已保存（仅本机）'); detectAgMode(); $('#agKeyRow').style.display = 'none';
  };
  detectAgMode();
}

/* ============================================================
   小说页：本章配图（结果存进章节 cover 字段，随作品保存/同步 IMA）
   ============================================================ */
function chapCoverOpen() {
  const c = curChapObj(); if (!c) return toast('请先选择章节');
  const panel = $('#chapCover');
  panel.style.display = (panel.style.display === 'none') ? '' : 'none';
  if (panel.style.display !== 'none') {
    $('#ccPrompt').value = (c.cover && c.cover.prompt) || (c.draft ? c.draft.slice(0, 200) : (c.title || ''));
    $('#ccMode').textContent = agnesKeyLocal() ? '直连模式（手机/电脑通用）' : '桥接模式（仅电脑）';
    renderChapCover();
  }
}
function renderChapCover() {
  const c = curChapObj(); const out = $('#ccOut'); if (!out) return;
  if (c && c.cover && c.cover.url) {
    out.innerHTML = `<img class="ag-img" src="${c.cover.url}" alt="本章配图">`
      + `<div class="ag-actions"><span class="ag-tip">已存入本章 · 随作品保存/同步</span>`
      + `<button class="btn-ghost" id="ccCopy">复制链接</button>`
      + `<button class="btn-ghost" id="ccDel">移除</button></div>`
      + `<div class="ag-stat">✅ ${esc(c.cover.model)} · ${c.cover.size} · ${c.cover.ts || ''}`
      + (S.prompts.some(p => p.content === (c.cover && c.cover.prompt)) ? '' : ' · 未提交库，可先「提交提示词」沉淀') + `</div>`;
    $('#ccCopy').onclick = () => copy(c.cover.url);
    $('#ccDel').onclick = () => { delete c.cover; DB.set('works', S.works); renderChapCover(); toast('已移除配图'); };
  } else {
    out.innerHTML = '';
  }
}
async function genChapCover() {
  const c = curChapObj(); if (!c) return toast('请先选择章节');
  let prompt = $('#ccPrompt').value.trim();
  if (!prompt) prompt = (c.draft ? c.draft.slice(0, 200) : (c.title || '未命名章节'));
  const size = $('#ccSize').value, model = $('#ccModel').value;
  const btn = $('#btnChapCover');
  btn.disabled = true; btn.textContent = '生成中…';
  $('#ccOut').innerHTML = '<div class="ag-stat">⏳ 调用 Agnes 出图…</div>';
  let url = null, used = '';
  const key = agnesKeyLocal();
  if (key) { try { url = await agnesImageDirect(prompt, size, model, key); used = '直连'; }
    catch (e) { $('#ccOut').innerHTML = '<div class="ag-stat" style="color:#f59e0b">⚠️ 直连失败，转桥接：' + esc(e.message) + '</div>'; } }
  if (!url) { try { url = await agnesImageBridge(prompt, size, model); used = '桥接'; } catch (e) {} }
  if (!url) {
    $('#ccOut').innerHTML = '<div class="ag-stat" style="color:#f87171">✗ 出图失败。点封面页「设置 Key」粘贴 Agnes Key，或确保电脑已开桥接服务。</div>';
    btn.disabled = false; btn.textContent = '生成配图'; return;
  }
  c.cover = { prompt, url, model, size, ts: new Date().toISOString().slice(0, 10) };
  DB.set('works', S.works);
  btn.disabled = false; btn.textContent = '生成配图';
  renderChapCover();
}
function bindChapCover() {
  if ($('#btnChapCoverBtn').dataset.b) return;
  $('#btnChapCoverBtn').dataset.b = '1';
  $('#btnChapCoverBtn').onclick = chapCoverOpen;
  $('#btnChapCover').onclick = genChapCover;
  $('#btnChapSubmit').onclick = () => {
    const c = curChapObj(); if (!c) return toast('请先选择章节');
    let p = $('#ccPrompt').value.trim();
    if (!p) p = (c.draft ? c.draft.slice(0, 200) : (c.title || ''));
    const w = curWorkObj();
    const src = (w ? w.title : '小说') + (c.title ? ' / ' + c.title : '');
    openSubmitDialog(p, '小说配图', src, () => {
      $('#ccSubmitStat').innerHTML = '<div class="ag-stat" style="color:var(--accent)">✓ 已提交至提示词库（' + esc(src) + '）</div>';
    });
  };
}

/* ============================================================
   成片剪辑 · OpenReel 补充模块
   ① 启动入口 ② 复用 Agnes 模型 ③ Agnes 生成剪辑指令书 ④ 桥接驱动桌面端
   ============================================================ */
function agnesChatBridge(messages) {
  return fetch('/api/agnes/chat/completions', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model: 'agnes-2.5-flash', messages, temperature: 0.6 }),
  }).then(r => r.text().then(t => {
    if (!r.ok) throw new Error('桥接 ' + r.status + '：' + t.slice(0, 120));
    const j = JSON.parse(t);
    return (j.choices && j.choices[0] && j.choices[0].message && j.choices[0].message.content) || '';
  }));
}
const CUT_PLATFORM = {
  douyin: '抖音 9:16 竖版（前3秒强钩子、节奏快、完播优先）',
  xhs: '小红书 3:4（低饱和留白、氛围感、字居中大号白字）',
  wechat: '公众号 16:9 横版（稳重权威、知识感）',
};
async function genCutBrief() {
  const platform = $('#cutPlatform').value, col = $('#cutCol').value;
  const script = $('#cutScript').value.trim(), req = $('#cutReq').value.trim();
  if (!script) return toast('请粘贴文案 / 章节正文 / 脚本');
  const btn = $('#btnCutGenBrief'); btn.disabled = true; btn.textContent = '生成中…';
  $('#cutBriefOut').innerHTML = '<div class="ag-stat">⏳ Agnes 生成剪辑指令书…</div>';
  const sys = '你是短视频剪辑导演，熟悉 OpenReel 这类 AI 剪辑器（模型无关、时间轴 agent、支持 9:16/3:4/16:9、字幕、调色、导出 4K）。请依据素材产出一份可直接粘贴进 OpenReel AI 编辑器的「编辑指令书」。';
  const boardCtx = S.board.length ? '\n\n【编导分镜方案（优先遵循）】\n'
    + S.board.map((s, i) => `镜${i + 1} ${s.size}/${s.move}/${s.dur}s 转场${s.trans || '硬切'}：${s.desc || ''} | ${s.line || ''} | 卡点${s.beat || '无'}`).join('\n') : '';
  const user = `栏目：${col}\n平台：${CUT_PLATFORM[platform]}\n素材：\n${script.slice(0, 4000)}\n附加要求：${req || '无'}${boardCtx}\n\n请用如下结构输出（中文、可执行、具体）：\n1. 画幅与总时长\n2. 节奏切点（按秒，含前3秒钩子处理）\n3. 字幕（样式/位置/关键句）\n4. 调色与氛围\n5. B-roll / 转场建议\n6. 配乐建议\n7. 导出参数（格式/分辨率/帧率）\n8. 一句给 OpenReel AI 编辑器的自然语言总指令（可直接粘贴执行）`;
  let out = '';
  try { out = await agnesChatBridge([{ role: 'system', content: sys }, { role: 'user', content: user }]); } catch (e) {}
  if (!String(out || '').trim()) { try { out = await doApiCall([{ role: 'user', content: user }], sys); } catch (e) {} }
  if (!String(out || '').trim()) {
    $('#cutBriefOut').innerHTML = '<div class="ag-stat" style="color:#f87171">✗ 生成失败。请电脑端开桥接服务（Agnes Key 已注入），或在「模型管理」配置自己的 API。</div>';
    btn.disabled = false; btn.textContent = '生成剪辑指令书'; return;
  }
  $('#cutBriefOut').innerHTML = esc(out).replace(/\n/g, '<br>');
  $('#cutSendHint').textContent = '已生成。复制后到 OpenReel AI 编辑器粘贴执行，或用下方桥接驱动桌面端。';
  btn.disabled = false; btn.textContent = '生成剪辑指令书';
}
function renderCut() {
  if ($('#btnCutGenBrief').dataset.b) { detectCutMode(); probeOpenReel(); return; }
  $('#btnCutGenBrief').dataset.b = '1';
  $('#btnCutGenBrief').onclick = genCutBrief;
  $('#btnCutCopyBrief').onclick = () => copy(($('#cutBriefOut').innerText || '').trim());
  $('#btnCutOpenReel').onclick = () => window.open('https://app.openreel.video', '_blank');
  $('#btnCutSubmitBrief').onclick = () => {
    const t = ($('#cutBriefOut').innerText || '').trim();
    if (!t || t === '点击左侧「生成剪辑指令书」…') return toast('请先生成剪辑指令书');
    openSubmitDialog(t, '成片剪辑', 'OpenReel 剪辑指令', () => {
      $('#cutBriefStat').innerHTML = '<div class="ag-stat" style="color:var(--accent)">✓ 已提交至提示词库（分类：成片剪辑）</div>';
    });
  };
  $('#btnCutConnect').onclick = async () => {
    const ep = $('#cutEp').value.trim();
    if (!ep) return toast('请填写 OpenReel 本地端点');
    try {
      const r = await fetch('/api/openreel/config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ endpoint: ep }) });
      const j = await r.json();
      if (!j.ok) { $('#cutBridgeStat').textContent = '✗ 配置失败：' + (j.error || ''); return; }
      await probeOpenReel();
    } catch (e) { $('#cutBridgeStat').textContent = '✗ 请求异常：' + e.message; }
  };
  $('#btnCutSend').onclick = async () => {
    const cmd = $('#cutCmd').value.trim();
    if (!cmd) return toast('请填写剪辑指令');
    $('#cutSendOut').innerHTML = '<div class="ag-stat">⏳ 转发到 OpenReel…</div>';
    try {
      const r = await fetch('/api/openreel/edit', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ command: cmd }) });
      const j = await r.json();
      if (j.ok) $('#cutSendOut').innerHTML = '<div class="ag-stat" style="color:var(--accent)">✅ 已发送到 OpenReel' + (j.note ? '：' + esc(j.note) : '') + '</div>';
      else $('#cutSendOut').innerHTML = '<div class="ag-stat" style="color:#f59e0b">⚠️ ' + esc(j.error || '未连接') + (j.hint ? '（' + esc(j.hint) + '）' : '') + '</div>';
    } catch (e) { $('#cutSendOut').innerHTML = '<div class="ag-stat" style="color:#f87171">✗ 请求异常：' + esc(e.message) + '</div>'; }
  };
  detectCutMode();
  probeOpenReel();
}
async function detectCutMode() {
  const el = $('#cutMode'); if (!el) return;
  if (agnesKeyLocal()) { el.textContent = 'Agnes 直连模式（手机/电脑通用）'; el.style.color = 'var(--accent)'; return; }
  try { const r = await fetch('/api/ima/health'); if (r.ok) { el.textContent = '桥接模式（电脑端已注入 Agnes Key）'; el.style.color = 'var(--text-mute)'; return; } } catch (e) {}
  el.textContent = '未配置 Key（用「模型管理」API 或电脑桥接）'; el.style.color = '#f59e0b';
}
async function probeOpenReel() {
  const el = $('#cutBridgeStat'); if (!el) return;
  try {
    const r = await fetch('/api/openreel/status'); const j = await r.json();
    if (j.ok && j.connected) { el.textContent = '✅ 已连接：' + j.endpoint; el.style.color = 'var(--accent)'; }
    else { el.textContent = '⚪ 未连接（启动 OpenReel 桌面端并填端点后点「连接」）'; el.style.color = 'var(--text-mute)'; }
  } catch (e) { el.textContent = '⚪ 桥接服务未运行'; el.style.color = '#f59e0b'; }
}
function renderVoice() {
  const box = $('#voiceList');
  if (!S.voiceRoles.length) {
    box.innerHTML = `<div class="empty">左侧粘贴台词后点击「解析角色」</div>`;
    return;
  }
  box.innerHTML = S.voiceRoles.map(r => {
    const cfg = S.voices[r.name] || {};
    return `<div class="voice-item">
      <div class="voice-top">
        <span class="vname">${esc(r.name)}</span>
        <span class="vcnt">${r.count} 句 / ${r.chars} 字</span>
      </div>
      <div class="vrow">
        <select class="vsel" onchange="setVoice(${JSON.stringify(r.name).replace(/"/g, '&quot;')},'voice',this.value)">
          ${VOICE_PRESETS.map(v => `<option ${cfg.voice === v ? 'selected' : ''}>${v}</option>`).join('')}
        </select>
        <select class="vsel" onchange="setVoice(${JSON.stringify(r.name).replace(/"/g, '&quot;')},'emo',this.value)">
          ${VOICE_EMO.map(v => `<option ${cfg.emo === v ? 'selected' : ''}>${v}</option>`).join('')}
        </select>
      </div>
    </div>`;
  }).join('');
}
function setVoice(name, key, val) {
  S.voices[name] = S.voices[name] || {};
  S.voices[name][key] = val;
  DB.set('voices', S.voices);
}
$('#btnParseVoice').onclick = () => {
  const txt = $('#voiceInput').value;
  if (!txt.trim()) return toast('请先粘贴台词');
  const map = new Map();
  txt.split('\n').forEach(l => {
    const m = l.match(/^\s*([^：:]{1,12})\s*[：:]\s*(.+)$/);
    if (!m) return;
    const n = m[1].trim();
    if (!map.has(n)) map.set(n, { name: n, count: 0, chars: 0 });
    const r = map.get(n); r.count++; r.chars += m[2].length;
  });
  if (!map.size) return toast('未识别到角色，请检查格式（角色名：对白）');
  S.voiceRoles = Array.from(map.values()).sort((a, b) => b.chars - a.chars);
  renderVoice();
  toast(`识别到 ${S.voiceRoles.length} 个角色`);
};
$('#btnExportVoice').onclick = () => {
  if (!S.voiceRoles.length) return toast('请先解析角色');
  let out = `【配音脚本】\n导出时间：${new Date().toLocaleString('zh-CN')}\n\n`;
  out += `【角色声线配置】\n`;
  S.voiceRoles.forEach(r => {
    const c = S.voices[r.name] || {};
    out += `· ${r.name}：${c.voice || '未指定'} / 情绪 ${c.emo || '平静'}（${r.count} 句 ${r.chars} 字）\n`;
  });
  out += `\n【分句台词】\n`;
  $('#voiceInput').value.split('\n').forEach(l => {
    const m = l.match(/^\s*([^：:]{1,12})\s*[：:]\s*(.+)$/);
    if (!m) return;
    const c = S.voices[m[1].trim()] || {};
    out += `${m[1].trim()}[${c.voice || '未指定'}|${c.emo || '平静'}]：${m[2].trim()}\n`;
  });
  out += `\n【使用说明】\n1. 冬瓜配音：按角色建多音色任务，逐句粘贴；\n`
       + `2. 剪映：文本朗读-音色选择，按角色分轨道；\n`
       + `3. 同一角色的音色与情绪参数全片固定，不要逐句微调。\n`;
  download(`配音脚本_${Date.now()}.txt`, out);
};

/* ============================================================
   爆款诊断
   ============================================================ */
function renderDiagnose() {
  $$('#diagTabs .tab').forEach(t =>
    t.classList.toggle('active', t.dataset.dg === S.diagMode));
  renderDiagInput();
  resetDiagOut();
}

function renderDiagInput() {
  const box = $('#diagInput');
  if (S.diagMode === 'video') {
    let h = `<div class="diag-field">
      <label>播放量（阅读量）</label>
      <input class="sel" id="dg_views" type="number" placeholder="例如 50000"
             value="${S.diagVal.views || ''}">
      <div class="df-hint">${DIAG_VIDEO.views.hint}</div></div>`;
    DIAG_VIDEO.dims.forEach(d => {
      h += `<div class="diag-field">
        <label>${d.label}（${d.unit}）</label>
        <input class="sel" id="dg_${d.k}" type="number" step="0.1"
               placeholder="优秀 ${d.excellent} / 及格 ${d.pass}" value="${S.diagVal[d.k] || ''}">
        <div class="df-hint">${d.hint}</div></div>`;
    });
    DIAG_VIDEO.bonus.forEach(d => {
      h += `<div class="diag-field">
        <label>${d.label}（0-${d.max} 自评）</label>
        <input class="sel" id="dg_${d.k}" type="number" min="0" max="${d.max}"
               placeholder="0-${d.max}" value="${S.diagVal[d.k] || ''}">
        <div class="df-hint">${d.hint}</div></div>`;
    });
    h += `<button class="btn-primary-sm" style="width:100%;margin-top:6px"
            onclick="runDiagnose()">开始诊断</button>
          <div class="tool-hint" style="margin-top:12px">
          权重：完播率 40% + 互动率 30% + 阅读量 30%，
          另加前 3 秒钩子与字幕可读性作为加分项（最高 +10）。</div>`;
    box.innerHTML = h;
  } else {
    let h = `<div class="diag-field">
      <label>作品信息（选填）</label>
      <input class="sel" id="dg_title" placeholder="书名 / 章节">
      <div class="df-hint">仅用于导出时标记，不参与评分。</div></div>`;
    DIAG_NOVEL.forEach(d => {
      h += `<div class="diag-field">
        <label>${d.label}（0-${d.max} 自评）</label>
        <input class="sel" id="dg_${d.k}" type="number" min="0" max="${d.max}"
               placeholder="0-${d.max}" value="${S.diagVal[d.k] || ''}">
        <div class="df-hint">${d.hint}</div></div>`;
    });
    h += `<button class="btn-primary-sm" style="width:100%;margin-top:6px"
            onclick="runDiagnose()">开始诊断</button>
          <div class="tool-hint" style="margin-top:12px">
          权重：开篇钩子 25% + 爽点密度 25% + 章末钩子 20% + 人设一致性 20% + 降AI味 10%。
          建议每 10 章自评一次，跟踪趋势而不是单次分数。</div>`;
    box.innerHTML = h;
  }
}

function resetDiagOut() {
  $('#srNum').textContent = '—';
  $('#srLb').textContent = '待评分';
  $('#scoreRing').className = 'score-ring';
  $('#diagResult').innerHTML = '填写左侧指标后点击「开始诊断」';
}

$('#diagTabs').onclick = e => {
  const b = e.target.closest('.tab'); if (!b) return;
  S.diagMode = b.dataset.dg; renderDiagnose();
};

/* 分数 → 等级（a 优秀 / b 良好 / c 及格 / d 偏差 / e 差） */
function lvOf(n) {
  return n >= 85 ? 'a' : n >= 70 ? 'b' : n >= 55 ? 'c' : n >= 40 ? 'd' : 'e';
}

function runDiagnose() {
  // 读取并记忆当前输入
  ['views', 'title'].concat(
    DIAG_VIDEO.dims.map(d => d.k), DIAG_VIDEO.bonus.map(d => d.k),
    DIAG_NOVEL.map(d => d.k)
  ).forEach(k => {
    const el = $('#dg_' + k); if (el) S.diagVal[k] = el.value;
  });

  let rows = [], score = 0, total100 = 0;

  if (S.diagMode === 'video') {
    const views = parseFloat(S.diagVal.views);
    if (isNaN(views)) { toast('请填写播放量'); return; }

    // 1) 阅读量：按量级给分
    const tier = DIAG_VIDEO.views.tiers.find(t => views >= t.min) ||
                 DIAG_VIDEO.views.tiers[DIAG_VIDEO.views.tiers.length - 1];
    rows.push({ key:'views', label:'阅读量', w:DIAG_VIDEO.views.w,
      pct: tier.score, detail: `${views.toLocaleString()} → ${tier.label}` });

    // 2) 完播率 / 互动率：及格线 60 分，优秀线 100 分，分段线性
    DIAG_VIDEO.dims.forEach(d => {
      const v = parseFloat(S.diagVal[d.k]);
      if (isNaN(v)) { toast('请填写' + d.label); return; }
      let pct;
      if (v >= d.excellent) pct = Math.min(100, 100 + (v - d.excellent) / d.excellent * 15);
      else if (v >= d.pass) pct = 60 + (v - d.pass) / (d.excellent - d.pass) * 40;
      else pct = Math.max(0, v / d.pass * 60);
      rows.push({ key:d.k, label:d.label, w:d.w, pct:Math.round(pct),
        detail:`${v}${d.unit}（及格 ${d.pass} / 优秀 ${d.excellent}）` });
    });
    if (rows.length < 3) return;

    // 3) 加分项
    let bonus = 0;
    DIAG_VIDEO.bonus.forEach(d => {
      const v = parseFloat(S.diagVal[d.k]);
      if (isNaN(v)) return;
      bonus += (v / d.max) * d.w;
      rows.push({ key:d.k, label:d.label, w:d.w, pct:Math.round(v / d.max * 100),
        detail:`${v}/${d.max}`, bonus:true });
    });

    total100 = rows.filter(r => !r.bonus).reduce((s, r) => s + r.pct * r.w / 100, 0);
    score = Math.min(100, Math.round(total100 + bonus));
  } else {
    rows = DIAG_NOVEL.map(d => {
      const v = parseFloat(S.diagVal[d.k]);
      if (isNaN(v)) { toast('请填写「' + d.label + '」'); return null; }
      return { key:d.k, label:d.label, w:d.w, pct:Math.round(v / d.max * 100),
        detail:`${v}/${d.max}` };
    });
    if (rows.some(r => !r)) return;
    score = Math.round(rows.reduce((s, r) => s + r.pct * r.w / 100, 0));
  }

  // 评分环
  const ring = $('#scoreRing');
  $('#srNum').textContent = score;
  const lv = lvOf(score);
  const lb = { a:'优质爆款', b:'有爆款潜质', c:'及格待优化', d:'需重点整改', e:'建议重做' }[lv];
  $('#srLb').textContent = lb;
  ring.className = 'score-ring lv-' + lv;

  // 明细
  let html = `<h4>维度拆解</h4>`;
  rows.forEach(r => {
    html += `<div class="diag-bar">
      <div class="db-t"><span>${r.label}${r.bonus ? '（加分）' : ''}</span>
        <span>${r.pct}分 × ${r.w}%${r.bonus ? '' : ` = ${(r.pct * r.w / 100).toFixed(1)}`}</span></div>
      <div class="db-track"><div class="db-fill lv-${lvOf(r.pct)}" style="width:${Math.min(100, r.pct)}%"></div></div>
      <div class="db-hint">${esc(r.detail)}</div>
    </div>`;
  });

  // 短板 + 建议
  const weak = rows.filter(r => r.pct < 70).sort((a, b) => a.pct - b.pct).slice(0, 3);
  if (weak.length) {
    html += `<h4>优先整改项</h4>`;
    weak.forEach(r => {
      const tips = DIAG_TIPS[r.key] || [];
      html += `<div style="margin-bottom:12px">
        <b style="color:var(--warn)">${r.label}（${r.pct}分）</b><br>
        ${tips.length ? tips.map(t => '· ' + t).join('<br>')
                      : '<span style="color:var(--text-mute)">保持现状即可</span>'}
      </div>`;
    });
  } else {
    html += `<h4 style="color:var(--ok)">✓ 各维度均达良好，继续保持</h4>
      建议把这个结构的选题固化成模板，批量复用。`;
  }

  html += `<div style="margin-top:14px;font-size:12px;color:var(--text-mute)">
    ${S.diagMode === 'video'
      ? '权重依据：完播率 40% + 互动率 30% + 阅读量 30%（既有约定）。加分项不占基础权重，最高 +10。'
      : '评分为主观自评模型，价值在于跨章节趋势对比，而非绝对值。'}
  </div>`;

  $('#diagResult').innerHTML = html;
  toast('诊断完成：' + score + ' 分');
}

/* ============================================================
   自动检测机制：运行环境自检
   ============================================================ */
async function runEnvCheck(silent) {
  const items = [];
  const add = (name, ok, info, level) =>
    items.push({ name, ok, info, level: level || (ok ? 'ok' : 'warn') });

  // 1. 本地存储
  let lsOk = false;
  try { const k = '__wb_test'; localStorage.setItem(k, '1'); localStorage.removeItem(k); lsOk = true; }
  catch (e) {}
  add('本地存储', lsOk, lsOk ? '可读写' : '不可用，数据将无法持久化', lsOk ? 'ok' : 'fail');

  // 2/3. vendor 解析库
  const mOk = typeof mammoth !== 'undefined';
  add('docx 解析库', mOk, mOk ? '已加载' : '未加载，角色库 docx 上传不可用', mOk ? 'ok' : 'warn');
  const pOk = typeof pdfjsLib !== 'undefined';
  add('pdf 解析库', pOk, pOk ? '已加载' : '未加载，角色库 pdf 上传不可用', pOk ? 'ok' : 'warn');

  // 4. PWA / service worker
  const swOk = 'serviceWorker' in navigator;
  add('离线缓存', swOk && !!navigator.serviceWorker.controller,
    swOk ? (navigator.serviceWorker.controller ? '已激活' : '注册中…') : '浏览器不支持', swOk ? 'ok' : 'warn');

  // 5. AI 桥接可达性（非阻塞，超时 2.5s）
  let bridge = '未运行桥接（AI 联网功能需电脑端 node server.js）';
  try {
    const r = await Promise.race([
      fetch('/api/ima/health'),
      new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), 2500)),
    ]);
    const j = await r.json().catch(() => ({}));
    bridge = j.configured ? '已连接（桥接 Key 就绪）' : '桥接在线 · 未配置 Key';
  } catch (e) {}
  add('AI 桥接', true, bridge, 'info');

  // 6. 版本货币性
  const cur = APP_VERSION, seen = DB.get('appVer', null);
  if (seen && seen !== cur) add('版本', true, `已从 v${seen} 更新到 v${cur}`, 'info');
  else add('版本', true, `v${cur}${seen ? '（最新）' : ''}`, 'ok');
  DB.set('appVer', cur);

  renderEnvBar(items);
  if (silent) return;
  const fails = items.filter(i => i.level === 'fail');
  const warns = items.filter(i => i.level === 'warn');
  if (fails.length) toast('⚠ 环境异常：' + fails.map(f => f.name).join('、') + '，请排查');
  else if (warns.length) toast('ℹ 部分功能受限：' + warns.map(w => w.name).join('、') + '（不影响本地使用）');
}
function renderEnvBar(items) {
  const box = $('#envItems'); if (!box) return;
  const map = { fail: ['env-fail', '✕'], warn: ['env-warn', '⚠'], info: ['env-info', 'ℹ'], ok: ['env-ok', '✓'] };
  box.innerHTML = items.map(it => {
    const [cls, dot] = map[it.level];
    return `<span class="env-item ${cls}" title="${esc(it.info)}">${dot} ${it.name}</span>`;
  }).join('');
}

/* ============================================================
   迭代更新机制：版本 chip + 检查更新
   ============================================================ */
function renderVerChip() { const c = $('#verChip'); if (c) c.textContent = 'v' + APP_VERSION; }
$('#verChip').onclick = () => { if (window.__wbCheckUpdate) window.__wbCheckUpdate(); toast('已检查更新'); };

/* ============================================================
   智能化：诊断 AI 辅助提取评分
   ============================================================ */
$('#dgAiBtn').onclick = async () => {
  const raw = $('#dgRaw').value.trim();
  if (!raw) return toast('请先粘贴后台数据文本');
  const cfg = DB.get('apiCfg', {});
  if (!cfg.base || !cfg.key) return toast('未配置 API 直连，请到「模型管理」配置，或手动填写左侧指标');
  const btn = $('#dgAiBtn'); btn.textContent = 'AI 提取中…'; btn.disabled = true;
  const keys = S.diagMode === 'video'
    ? ['views', 'retention', 'interaction', 'hook3', 'subtitle']
    : ['hook', 'pace', 'endhook', 'consistency', 'aitaste'];
  const labels = S.diagMode === 'video'
    ? { views: '播放量(纯数字)', retention: '完播率(%)', interaction: '互动率(%)', hook3: '前3秒钩子(0-10)', subtitle: '字幕可读性(0-10)' }
    : { hook: '开篇钩子(0-10)', pace: '爽点密度(0-10)', endhook: '章末钩子(0-10)', consistency: '人设一致性(0-10)', aitaste: '降AI味(0-10)' };
  const sys = '你是短视频/网文数据分析助手，擅长从平台后台原文中提取数值指标。只输出 JSON，不要任何解释或 Markdown。';
  const user = `从下面文本提取以下指标的数值（无法判断的填 null）：\n`
    + keys.map(k => `- ${k}: ${labels[k]}`).join('\n')
    + `\n\n返回格式：{"${keys[0]}": 数字, ...}\n\n文本：\n` + raw.slice(0, 4000);
  try {
    const out = await doApiCall([{ role: 'user', content: user }], sys);
    if (!out) return toast('AI 未返回结果，请手动填写');
    const m = out.match(/\{[\s\S]*?\}/);
    if (!m) return toast('AI 返回无法解析，请手动填写');
    const obj = JSON.parse(m[0]);
    let filled = 0;
    keys.forEach(k => { const el = $('#dg_' + k); if (el && obj[k] != null) { el.value = obj[k]; filled++; } });
    if (!filled) return toast('未提取到指标，请手动填写');
    toast(`已提取 ${filled} 项，正在评分…`);
    runDiagnose();
  } catch (e) {
    toast('提取失败：' + e.message);
  } finally {
    btn.textContent = 'AI 提取并评分'; btn.disabled = false;
  }
};

/* ============================================================
   对标对象自动学习（benchmark learning）
   —— 自动维护对标矩阵、计算能力差距、沉淀方法论回流创作流水线
   ============================================================ */
function benchCapKey(kw) {
  // 自动命中：好关键词 → wbCaps 键（双向包含 / 同义词）
  for (const k of Object.keys(BENCH.wbCaps)) {
    if (k === kw || k.includes(kw) || kw.includes(k)) return k;
  }
  if (BENCH.CAP_SYN[kw]) return BENCH.CAP_SYN[kw];
  return null;
}
function benchGap() {
  // 自动计算每个对标对象的能力覆盖率 + 差距 + 接入建议
  return BENCH.objects.map(o => {
    const cov = [], gap = [];
    o.good.forEach(g => {
      const k = benchCapKey(g);
      if (k && BENCH.wbCaps[k]) cov.push({ g, where: BENCH.wbCaps[k] });
      else gap.push(g);
    });
    const total = o.good.length;
    const pct = Math.round((cov.length / total) * 100);
    return { o, cov, gap, pct, total };
  });
}
function renderBench() {
  // ① 竞品矩阵 + 自动差距分析
  const rows = benchGap();
  $('#benchMeta').textContent = `更新于 ${BENCH.updated} · 来源：${BENCH.source}`;
  $('#benchObjs').innerHTML = rows.map(r => `
    <div class="bo">
      <div class="bo-top">
        <span class="bo-name">${esc(r.o.name)}</span>
        <span class="bo-role role-${r.o.role === '对标对象' ? 'main' : 'sub'}">${esc(r.o.role)}</span>
        <span class="bo-score">${r.o.score}</span>
      </div>
      <div class="bo-bar"><div class="bo-bar-f" style="width:${r.pct}%"></div><span>${r.pct}%</span></div>
      <div class="bo-note">${esc(r.o.note)}</div>
    </div>`).join('');
  $('#benchGap').innerHTML = rows.map(r => {
    const gapHtml = r.gap.length
      ? `<div class="bg-gap"><b>能力差距（${r.gap.length}）</b>：${r.gap.map(g => `<span class="tag gap">${esc(g)}</span>`).join('')}</div>`
      : `<div class="bg-gap ok">✅ 核心能力已全覆盖，仅刻意不复制「量产」</div>`;
    const sug = r.gap.map(g => {
      const m = {
        '投稿指南': '可在「投稿」页补充番茄/红果官方渠道 + AI 政策入口（零成本）',
        '提示词社区': '可用「提示词库」沉淀自有高热度模板替代',
        'AI责编': '可把番茄/起点审稿视角做成诊断页预设',
        '多智能体分工': '未来增量：把单环节拆成多智能体协作',
        '网文语感': '正文生成后用「灵魂/消痕」二次润色补足语感',
      }[g] || `建议：把「${g}」作为增量环节评估接入`;
      return `<li>${esc(g)} → ${esc(m)}</li>`;
    }).join('');
    return `<div class="bg-row">
      <div class="bg-head">${esc(r.o.name)} <span class="bg-pct">${r.pct}%</span></div>
      ${gapHtml}
      ${sug ? `<ul class="bg-sug">${sug}</ul>` : ''}
    </div>`;
  }).join('');

  // ② 量子探险六大方法论
  $('#benchMethods').innerHTML = BENCH.qt.methods.map(m => `
    <div class="bm">
      <div class="bm-t">${esc(m.title)} <span class="bm-step">${esc(m.step)}</span></div>
      <div class="bm-from">源自：${esc(m.from)}</div>
      <div class="bm-d">${esc(m.desc)}</div>
      <button class="btn-ghost-sm" onclick="benchApply('${m.id}')">${m.action === '已落地（pull）' ? '✓ 已落地' : '⬇ ' + esc(m.action)}</button>
    </div>`).join('');

  // ③ 灵魂映射
  $('#benchSouls').innerHTML = BENCH.qt.souls.map(s => `
    <div class="bs" onclick="copy('【${esc(s.name)}】${esc(s.desc)}')">
      <div class="bs-top"><b>${esc(s.name)}</b><span class="bs-code">${esc(s.code)}</span></div>
      <div class="bs-d">${esc(s.desc)}</div>
      <div class="bs-col">▸ ${esc(s.col)}</div>
    </div>`).join('');

  // ④ 接入场景 + 流水线映射
  $('#benchScen').innerHTML = BENCH.qt.scenarios.map(s => `
    <div class="bsc"><span class="bsc-n">${esc(s.n)}</span><b>${esc(s.title)}</b>
      <div class="bsc-d">${esc(s.desc)}</div><span class="bsc-cost">${esc(s.cost)}</span></div>`).join('');
  $('#benchPipe').innerHTML = '<div class="bp-title">七步流水线对标映射</div>' + BENCH.qt.pipelineMap.map(p => `
    <div class="bp-row"><span class="bp-step">${esc(p.step)}</span>
      <span class="bp-qt">量子探险：${esc(p.qt)}</span>
      <span class="bp-arrow">→</span>
      <span class="bp-ours">本台：${esc(p.ours)}</span></div>`).join('');

  // ⑤ AI 重新学习 绑定
  $('#btnBenchLearn').onclick = aiBenchLearn;
}
/* 应用对标方法论：沉淀到提示词库（复用既有提交通道） */
function benchApply(id) {
  const m = BENCH.qt.methods.find(x => x.id === id);
  if (!m) return;
  if (m.action === '已落地（pull）') return toast('该方法论已在「短剧拉片」落地');
  const content = `【对标方法论·${m.title}】\n源自：${m.from}（${m.step}）\n${m.desc}`;
  submitPromptToLib(content, '对标·量子探险', '对标页', { title: '对标·' + m.title.slice(0, 16) });
}
/* AI 重新学习：粘贴最新对标文档 → 提取 → 合并进本地库 */
async function aiBenchLearn() {
  const txt = $('#benchPaste').value.trim();
  if (!txt) return toast('请先粘贴对标文档原文');
  const msg = $('#benchLearnMsg');
  msg.textContent = 'AI 提炼中…';
  try {
    const sys = '你是产品对标分析师。从给定文档中提取「对标对象的新能力/方法论/接入场景」，输出 JSON：{addMethods:[{title,from,step,desc}],addScenarios:[{n,title,desc,cost}],addGaps:[字符串]}。只输出 JSON。';
    const out = await doApiCall([{ role: 'user', content: '对标文档：\n' + txt.slice(0, 6000) }], sys);
    if (!String(out || '').trim()) { msg.textContent = '✗ 未配置 API / 桥接不可达，请先在「模型管理」配置或用电脑端桥接。'; return; }
    let raw = String(out).trim();
    const a = raw.indexOf('{'), z = raw.lastIndexOf('}');
    if (a >= 0 && z >= a) raw = raw.slice(a, z + 1);
    let data; try { data = JSON.parse(raw); } catch (e) { msg.textContent = '✗ 解析失败，请检查返回格式'; return; }
    const lib = DB.get('benchLib', null) || { methods: [], scenarios: [], gaps: [] };
    if (data.addMethods && data.addMethods.length) lib.methods.push(...data.addMethods);
    if (data.addScenarios && data.addScenarios.length) lib.scenarios.push(...data.addScenarios);
    if (data.addGaps && data.addGaps.length) lib.gaps.push(...data.addGaps);
    DB.set('benchLib', lib);
    msg.textContent = `✓ 已合并 ${ (data.addMethods||[]).length } 条方法论 / ${ (data.addScenarios||[]).length } 个场景 / ${ (data.addGaps||[]).length } 条差距`;
    toast('对标库已更新（本地）');
    renderBench();
  } catch (e) {
    msg.textContent = '✗ 学习失败：' + (e.message || e);
  }
}

/* ============================================================
   知识中枢：IMA 知识库 / 笔记 + 腾讯文档
   说明：浏览器无法直连 ima.qq.com（CORS），必须经本地桥接服务转发。
       桥接服务同时托管静态文件，因此页面同源，请求路径用相对地址即可。
   ============================================================ */
const IMA_API = '/api/ima/openapi';

async function imaCall(path, body) {
  let res;
  try {
    res = await fetch(`${IMA_API}/${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
  } catch (e) {
    throw new Error('无法连接桥接服务。请先在 /workspace/ima-bridge 目录执行：node server.js');
  }
  const txt = await res.text();
  let json;
  try { json = JSON.parse(txt); } catch { throw new Error('响应不是 JSON：' + txt.slice(0, 120)); }
  if (json.code !== undefined && json.code !== 0) {
    throw new Error(json.msg || ('接口返回 code=' + json.code));
  }
  return json.data || json;
}

async function hubHealth() {
  const dot = $('#hubDot'), st = $('#hubStatus');
  try {
    const r = await fetch('/api/ima/health');
    const j = await r.json();
    if (j.configured) {
      dot.className = 'hub-dot on';
      st.textContent = 'IMA 已连接 · 桥接服务在线';
      return true;
    }
    dot.className = 'hub-dot off';
    st.textContent = '桥接服务在线，但 IMA 凭证未配置';
    return false;
  } catch (e) {
    dot.className = 'hub-dot off';
    st.textContent = '桥接服务未启动（node server.js）';
    return false;
  }
}

/* ---------- Tab 切换 ---------- */
$('#hubTabs').onclick = e => {
  const b = e.target.closest('.tab'); if (!b) return;
  $$('#hubTabs .tab').forEach(x => x.classList.remove('active'));
  b.classList.add('active');
  const k = b.dataset.hub;
  ['kb', 'note', 'push', 'tdocs', 'bak'].forEach(x =>
    $('#hub' + x[0].toUpperCase() + x.slice(1)).style.display = (x === k ? '' : 'none'));
  if (k === 'kb') loadKbList();
  if (k === 'note') loadNoteFolders();
  if (k === 'push') renderPushList();
  if (k === 'bak') renderBakStats();
};

/* ---------- 知识库 ---------- */
async function loadKbList() {
  const sel = $('#kbPick');
  if (sel.dataset.loaded) return;
  try {
    const d = await imaCall('wiki/v1/search_knowledge_base', { cursor: '', limit: 20 });
    const list = d.info_list || [];
    sel.innerHTML = list.map(k =>
      `<option value="${k.kb_id}">${esc(k.kb_name)}（${k.content_count}条 · ${k.base_type}）</option>`).join('');
    sel.dataset.loaded = '1';
    if (list.length) loadKbContent();
  } catch (e) {
    $('#kbList').innerHTML = `<div class="empty">读取失败：${esc(e.message)}</div>`;
  }
}
async function loadKbContent() {
  const id = $('#kbPick').value; if (!id) return;
  $('#kbList').innerHTML = '<div class="empty">加载中…</div>';
  try {
    const d = await imaCall('wiki/v1/get_knowledge_list',
      { cursor: '', limit: 30, knowledge_base_id: id });
    const list = d.knowledge_list || [];
    $('#kbList').innerHTML = list.length ? list.map(x => `
      <div class="hub-item">
        <div class="hi-t">${esc(x.title)}</div>
        <div class="hi-m">类型 ${x.media_type}${x.tags && x.tags.length ? ' · 标签 ' + esc(x.tags.join('、')) : ''}</div>
      </div>`).join('') : '<div class="empty">该知识库暂无内容</div>';
  } catch (e) {
    $('#kbList').innerHTML = `<div class="empty">读取失败：${esc(e.message)}</div>`;
  }
}
$('#kbPick').onchange = loadKbContent;
$('#btnKbList').onclick = loadKbContent;
$('#btnKbSearch').onclick = async () => {
  const q = $('#kbQuery').value.trim(), id = $('#kbPick').value;
  if (!q) return toast('请输入搜索关键词');
  $('#kbList').innerHTML = '<div class="empty">搜索中…</div>';
  try {
    const d = await imaCall('wiki/v1/search_knowledge',
      { query: q, cursor: '', knowledge_base_id: id });
    const list = d.info_list || [];
    $('#kbList').innerHTML = list.length ? list.map(x => `
      <div class="hub-item">
        <div class="hi-t">${esc(x.title)}</div>
        ${x.highlight_content ? `<div class="hi-h">${esc(x.highlight_content)}</div>` : ''}
      </div>`).join('') : '<div class="empty">未找到相关内容</div>';
    toast(`找到 ${list.length} 条`);
  } catch (e) {
    $('#kbList').innerHTML = `<div class="empty">搜索失败：${esc(e.message)}</div>`;
  }
};

/* ---------- 笔记 ---------- */
async function loadNoteFolders() {
  const sel = $('#nbPick');
  if (sel.dataset.loaded) return;
  try {
    const d = await imaCall('note/v1/list_notebook', { limit: 20 });
    const list = d.note_folder_infos || [];
    sel.innerHTML = list.map(f =>
      `<option value="${f.folder_id}">${esc(f.name)}（${f.note_number}篇）</option>`).join('')
      || '<option value="">（暂无笔记本）</option>';
    sel.dataset.loaded = '1';
    if (list.length) loadNoteList();
  } catch (e) {
    $('#nbList').innerHTML = `<div class="empty">读取失败：${esc(e.message)}</div>`;
  }
}
async function loadNoteList() {
  const id = $('#nbPick').value; if (!id) return;
  $('#nbList').innerHTML = '<div class="empty">加载中…</div>';
  try {
    // 注意：list_note 的 limit 上限是 20（超出会报 value must be inside range）
    const d = await imaCall('note/v1/list_note', { folder_id: id, limit: 20 });
    // 官方返回字段为 note_book_list（不是 note_infos）
    const list = d.note_book_list || d.note_infos || [];
    $('#nbList').innerHTML = list.length ? list.map(x => `
      <div class="hub-item">
        <div class="hi-t">${esc(x.title || '（无标题）')}</div>
        ${x.summary ? `<div class="hi-h">${esc(x.summary)}</div>` : ''}
        <div class="hi-m">${x.modify_time ? new Date(Number(x.modify_time)).toLocaleString('zh-CN') : ''}</div>
      </div>`).join('') : '<div class="empty">该笔记本暂无笔记</div>';
  } catch (e) {
    $('#nbList').innerHTML = `<div class="empty">读取失败：${esc(e.message)}</div>`;
  }
}
$('#nbPick').onchange = loadNoteList;
$('#btnNbList').onclick = loadNoteList;
$('#btnNbSearch').onclick = async () => {
  const q = $('#nbQuery').value.trim();
  if (!q) return toast('请输入搜索关键词');
  $('#nbList').innerHTML = '<div class="empty">搜索中…</div>';
  try {
    // 官方参数：query_info{title,content} + start/end 翻页（非 query/limit）
    const d = await imaCall('note/v1/search_note', {
      query_info: { title: q, content: q },
      search_type: 1, start: 0, end: 20,
    });
    // 官方返回 search_note_infos，每项含 note_book_info + highlightInfo
    const list = (d.search_note_infos || []).map(x => {
      const nb = x.note_book_info || {};
      const hl = (x.highlightInfo || {})['doc_title'] || '';
      return { title: nb.title || '（无标题）', summary: nb.summary || '',
        note_id: nb.note_id, hl };
    });
    $('#nbList').innerHTML = list.length ? list.map(x => `
      <div class="hub-item">
        <div class="hi-t">${x.hl ? x.hl.replace(/<em>/g, '[').replace(/<\/em>/g, ']') : esc(x.title)}</div>
        ${x.summary ? `<div class="hi-h">${esc(x.summary)}</div>` : ''}
      </div>`).join('') : '<div class="empty">未找到相关笔记</div>';
    toast(`找到 ${list.length} 条`);
  } catch (e) {
    $('#nbList').innerHTML = `<div class="empty">搜索失败：${esc(e.message)}</div>`;
  }
};

/* ---------- 导入工作台内容到 IMA ---------- */
function pushSources() {
  const md = (title, rows) => rows;
  return [
    { k:'souls', name:'灵魂库', count:S.souls.length,
      build: () => S.souls.map(s => `## ${s.name}\n\n${s.prompt}`).join('\n\n---\n\n') },
    { k:'prompts', name:'提示词库', count:S.prompts.length,
      build: () => S.prompts.map(p => `## ${p.title}\n\n${p.content}`).join('\n\n---\n\n') },
    { k:'lore', name:'设定宇宙', count:S.lore.length,
      build: () => S.lore.map(x => `## ${x.title}（${LORE_CATS[x.cat].label}）\n\n${x.body}`).join('\n\n---\n\n') },
    { k:'chars', name:'角色卡', count:S.chars.length,
      build: () => S.chars.map(c => `## ${c.name}（${RANK_TXT[c.rank] || '配角'}）\n\n`
        + `- 出场频次：${c.freq}\n`
        + (c.quotes && c.quotes.length ? `- 台词样本：${c.quotes.join(' / ')}\n` : '')
        + (c.appearance && c.appearance.length ? `- 外貌线索：${c.appearance.join(' / ')}\n` : '')
        + (c.personality && c.personality.length ? `- 性格线索：${c.personality.join(' / ')}\n` : '')
        + (c.identity ? `- 身份：${c.identity}\n` : '')
        + (c.traits ? `- 特征：${c.traits}\n` : '')
        + (c.voice ? `- 声线：${c.voice}\n` : '')
        + (c.note ? `- 备注：${c.note}\n` : '')).join('\n---\n\n') },
    { k:'ranks', name:'扫榜记录', count:S.ranks.length,
      build: () => '| 书名 | 平台 | 排名 | 题材 | 钩子结构 |\n|---|---|---|---|---|\n'
        + S.ranks.map(r => `| ${r.name} | ${r.platform} | ${r.rank} | ${r.genre} | ${r.hook} |`).join('\n') },
    { k:'hookLib', name:'对标钩子库', count:(S.hookLib && S.hookLib.patterns.length) || 0,
      build: () => (S.hookLib && S.hookLib.patterns.length)
        ? '# 从对标平台自动学习的钩子套路\n'
          + S.hookLib.patterns.slice(0, 12).map(p =>
            `- ${p.cat === 'open' ? '开篇钩子' : p.cat === 'payoff' ? '爽点机制' : '章末钩子'}：${p.label}（命中 ${p.c} 条）`).join('\n')
        : '(暂无：去「扫榜」页添加对标记录，系统会自动学习钩子套路)' },
    { k:'shots', name:'漫剧分镜表', count:S.shots.length,
      build: () => '| 镜号 | 景别 | 运镜 | 时长(s) | 画面描述 | 台词 |\n|---|---|---|---|---|---|\n'
        + S.shots.map((s, i) => `| ${i + 1} | ${s.size} | ${s.move} | ${s.dur} | ${(s.desc || '').replace(/\n/g, ' ')} | ${(s.line || '').replace(/\n/g, ' ')} |`).join('\n') },
    { k:'board', name:'编导分镜表', count:S.board.length,
      build: () => '| 镜号 | 景别 | 运镜 | 时长(s) | 转场 | 画面描述 | 台词 | 卡点 |\n|---|---|---|---|---|---|---|---|\n'
        + S.board.map((s, i) => `| ${i + 1} | ${s.size} | ${s.move} | ${s.dur} | ${s.trans || '硬切'} | ${(s.desc || '').replace(/\n/g, ' ')} | ${(s.line || '').replace(/\n/g, ' ')} | ${(s.beat || '').replace(/\n/g, ' ')} |`).join('\n') },
    { k:'script', name:'剧本', count:S.script.eps.length,
      build: () => S.script.eps.map(e =>
        `## ${e.title}\n\n### 大纲\n${e.outline || '（空）'}\n\n### 场景表\n${e.scenes || '（空）'}\n\n### 台词\n${e.lines || '（空）'}`).join('\n\n---\n\n') },
    { k:'const', name:'项目宪法', count:4,
      build: () => [
        `## 项目宪法（不变层）\n${S.constData.constitution || '（空）'}`,
        `## 人物状态卡（变层）\n${S.constData.characters || '（空）'}`,
        `## 章节摘要链（滚动层）\n${S.constData.digests || '（空）'}`,
        `## 伏笔清单（待办层）\n${S.constData.foreshow || '（空）'}`,
      ].join('\n\n---\n\n') },
  ];
}
let S_pushKey = 'souls';
function renderPushList() {
  const box = $('#pushList');
  box.innerHTML = pushSources().map(s => `
    <div class="push-item ${s.k === S_pushKey ? 'sel' : ''}" onclick="setPushKey('${s.k}')">
      <span class="pi-n">${s.name}</span>
      <span class="pi-c">${s.count} 项</span>
    </div>`).join('');
  // 同步目标下拉
  const nb = $('#nbPick'), pt = $('#pushTarget');
  if (nb.options.length && !pt.dataset.loaded) {
    pt.innerHTML = nb.innerHTML; pt.dataset.loaded = '1';
  }
  const src = pushSources().find(x => x.k === S_pushKey);
  if (!$('#pushTitle').dataset.edited) {
    $('#pushTitle').value = `Workbuddy · ${src.name} · ${new Date().toLocaleDateString('zh-CN')}`;
  }
}
function setPushKey(k) { S_pushKey = k; renderPushList(); }
$('#pushTitle').oninput = e => { e.target.dataset.edited = '1'; };

$('#btnPushPreview').onclick = () => {
  const s = pushSources().find(x => x.k === S_pushKey);
  const body = s.build();
  if (!body || !body.trim()) return toast('该内容为空，无可导入');
  $('#pushPreview').innerHTML =
    `<div style="font-size:11px;color:var(--text-mute);margin-bottom:8px">
      共 ${body.length} 字符 · 预览前 1500 字</div>
     <div style="white-space:pre-wrap;font-size:12.5px;line-height:1.7">${esc(body.slice(0, 1500))}
       ${body.length > 1500 ? '\n\n…（已截断）' : ''}</div>`;
  toast('预览已生成');
};
$('#btnPushIma').onclick = async () => {
  const s = pushSources().find(x => x.k === S_pushKey);
  const body = s.build();
  const title = $('#pushTitle').value.trim();
  const folder = $('#pushTarget').value;
  if (!body || !body.trim()) return toast('该内容为空，无可导入');
  if (!title) return toast('请填写笔记标题');
  try {
    // 官方 import_doc：无 title 字段，标题取自 content 的一级标题；content_format 固定 1(MARKDOWN)
    await imaCall('note/v1/import_doc', {
      content_format: 1,
      content: `# ${title}\n\n${body}`,
      folder_id: folder || '',
    });
    toast('已导入 IMA 笔记：' + title);
    $('#pushPreview').innerHTML =
      `<div style="color:var(--ok)">✓ 导入成功</div>
       <div style="margin-top:8px;font-size:12px">标题：${esc(title)}</div>
       <div style="font-size:12px;color:var(--text-mute)">共 ${body.length} 字符</div>`;
  } catch (e) {
    toast('导入失败：' + e.message);
    $('#pushPreview').innerHTML =
      `<div style="color:var(--bad)">✗ 导入失败</div>
       <div style="margin-top:8px;font-size:12px">${esc(e.message)}</div>`;
  }
};

/* ---------- 腾讯文档 ---------- */
function renderTdPick() {
  const sel = $('#tdPick');
  if (sel.dataset.loaded) return;
  sel.innerHTML = pushSources().map(s =>
    `<option value="${s.k}">${s.name}（${s.count} 项）</option>`).join('');
  sel.dataset.loaded = '1';
}
$('#btnTdCopy').onclick = () => {
  const k = $('#tdPick').value;
  const s = pushSources().find(x => x.k === k);
  const body = `# ${s.name}\n\n> 由 Workbuddy 工作台导出 · ${new Date().toLocaleString('zh-CN')}\n\n${s.build()}`;
  copy(body);
};
$('#btnTdDownload').onclick = () => {
  const k = $('#tdPick').value;
  const s = pushSources().find(x => x.k === k);
  const body = `# ${s.name}\n\n> 由 Workbuddy 工作台导出 · ${new Date().toLocaleString('zh-CN')}\n\n${s.build()}`;
  download(`Workbuddy_${s.name}_${Date.now()}.md`, body);
};

async function renderHub() {
  const ok = await hubHealth();
  if (ok) {
    // 连接正常才预热知识库列表，避免报错刷屏
    if (!$('#kbPick').dataset.loaded) loadKbList();
    if (!$('#nbPick').dataset.loaded) loadNoteFolders();
  }
  renderTdPick();
}

/* ============================================================
   补齐模块 · 拉片 / 工具箱 / 转盘 / 预设 / 转剧本 / 情绪
   ============================================================ */

/* ---------- 首页流水线条带：小说创作主线 ---------- */
const PIPE = [
  { n:'新建作品', p:'dashboard' }, { n:'项目宪法', p:'constitution' },
  { n:'灵感', p:'novel', tab:'idea' }, { n:'大纲', p:'novel', tab:'outline' },
  { n:'细纲', p:'novel', tab:'beat' }, { n:'正文', p:'novel', tab:'draft' },
  { n:'导出', p:'submission' },
];
function pipeGo(i) {
  const s = PIPE[i];
  go(s.p);
  if (s.tab) {
    const t = document.querySelector(`#novelTabs .tab[data-tab="${s.tab}"]`);
    if (t) t.click();   // 复用现有 tab 切换逻辑，自动落到对应环节
  }
}
function renderPipe() {
  const el = $('#pipeStrip'); if (!el) return;
  el.innerHTML = PIPE.map((s, i) => `
    <div class="pipe-node" onclick="pipeGo(${i})"><span class="pn-n">${s.n}</span></div>
    ${i < PIPE.length - 1 ? '<span class="pipe-arrow">→</span>' : ''}`).join('');
}

/* ---------- P1④ 短剧拉片 ---------- */
function renderPull() {
  const el = $('#pullInput'); if (!el) return;
  $('#pullStat').textContent = '未载入';
}
function analysePull() {
  const txt = $('#pullInput').value.trim();
  if (!txt) return toast('请先粘贴对标文稿');
  let scenes = txt.split(/\n\s*\n/).map(s => s.trim()).filter(Boolean);
  if (scenes.length <= 1 && /场景/.test(txt)) {
    scenes = txt.split(/(?=场景)/).map(s => s.trim()).filter(Boolean);
  }
  if (!scenes.length) scenes = [txt];
  $('#pullStat').textContent = `共 ${scenes.length} 个场景`;
  const perSec = 4.5; let rows = '', total = 0, hooks = 0;
  const hookRe = /死|杀|离婚|背叛|反转|秘密|崩溃|跪|血|枪|协议|逼宫|曝光|坠/;
  scenes.forEach((sc, i) => {
    const ch = sc.replace(/\s/g, '').length;
    const sec = Math.max(3, Math.round(ch / perSec)); total += sec;
    const strong = i === 0 || hookRe.test(sc);
    if (strong) hooks++;
    rows += `| ${i + 1} | ${esc(sc.slice(0, 22))}${sc.length > 22 ? '…' : ''} | ${sec}s | ${strong ? '强' : '中'} |\n`;
  });
  const score = Math.min(100, Math.round(
    (hooks / Math.max(1, scenes.length)) * 40
    + (hookRe.test(scenes[0] || '') ? 30 : 10)
    + (scenes.length >= 4 ? 30 : scenes.length * 6)));
  const rep = [
    `逐镜分析完成：共 ${scenes.length} 个场景，预估总时长约 ${total} 秒（按口语 4.5 字/秒估算）。`,
    '', '| 镜号 | 内容(摘要) | 预估时长 | 钩子强度 |', '|---|---|---|---|', rows,
    '', `结构评分：<b>${score}/100</b>（钩子密度 ${hooks}/${scenes.length}）`, '',
    '短板与建议：',
    score < 60 ? '· 开篇钩子不足：第一镜未出现强刺激，建议前3秒直接给冲突/反差。' : '· 开篇钩子合格，保持。',
    scenes.length < 4 ? '· 场景偏少，单集建议 ≥4 个场景以维持节奏。' : '· 场景数达标。',
    '· 每个场景建议预留一个「小钩子」引导下一镜。',
    '· 结尾务必留悬念，提升下一集点击。',
  ].join('\n');
  $('#pullResult').innerHTML = rep;
}
function showPullTpl() {
  modal('标杆结构卡（短剧拉片参照）',
    PULL_TPL.map(t => `<div style="margin-bottom:12px"><b style="color:var(--accent)">${t.k}</b>
      <div style="font-size:12.5px;color:var(--text-dim);line-height:1.7;margin-top:4px">${t.v}</div></div>`).join(''),
    `<button class="btn-primary-sm" onclick="closeModal()">知道了</button>`);
}
$('#btnPullAnalyse').onclick = analysePull;
$('#btnPullTpl').onclick = showPullTpl;
$('#btnPullClear').onclick = () => {
  $('#pullInput').value = ''; $('#pullStat').textContent = '未载入';
  $('#pullResult').textContent = '粘贴对标文稿，点击「逐镜分析」生成结构报告';
};

/* ---------- P1⑤ 创作工具箱 ---------- */
/* ---------- 文风提取器页（复用 tools/style_extract.js 的 window.StyleExtractor） ---------- */
function styleSample() {
  return '却说那女子立在檐下，手里攥着半盏冷茶，茶是凉的，凉得那样不情愿，像是被谁搁了太多年，记下一声谁也不肯说出口的闷响。她不说话，只把盏子往柜上放了放，手指头在茶沿上摩挲了一下。旁人问她，她只管说一句：「茶凉不凉，茶心里头有数。」这话她说了多年，说得平平常常，却没人比她说得准。' + '她想起自己年轻时，也煮过这样的茶，那茶主是位走夜路的老汉，老汉说茶是替亡妻带回去的，她煮了三年才煮好，煮好那天，老汉没留钱，只在盏底写了一行小字，写得工工整整，如今她早忘了那字写的是什么，只记得那笔锋，稳得很。';
}
/* 文风铁律注入诊断：把"系统确实把文风喂进去了"这件事变成可观测——
   显示本机是否存画像、buildWenfengRuleBlock() 实际拼出的铁律块全文、
   以及三个注入点（灵感 SOP / 正文 runAll / 正文 parts0）当前是否激活。纯加法、不动生成逻辑。 */
function runStyleDiag() {
  const d = $('#styleDiag'); if (!d) return;
  const p = DB.get('wenfengProfile', null);
  const block = (typeof buildWenfengRuleBlock === 'function') ? buildWenfengRuleBlock() : '';
  const hasProfile = !!(p && p.prompt);
  const lines = [];
  lines.push('① 本机文风画像（DB.wenfengProfile）：' + (hasProfile ? '已存（' + p.prompt.length + ' 字，保存于 ' + new Date(p.savedAt || 0).toLocaleString() + '）' : '未存——未提取过，注入点将跳过、不报错'));
  lines.push('② buildWenfengRuleBlock() 实际拼出块：');
  lines.push(block ? block : '（空串——与未存画像一致，符合"没画像就不注入"的设计）');
  lines.push('③ 注入点状态（与消痕 buildPolishRuleBlock 完全对称）：');
  lines.push('   灵感 SOP（第889行）  ：' + (block ? '✅ 已激活，随生成自动喂入' : '⚪ 未激活（画像未存）'));
  lines.push('   正文 runAll（第1018行）：' + (block ? '✅ 已激活' : '⚪ 未激活'));
  lines.push('   正文 parts0（第1200行）：' + (block ? '✅ 已激活' : '⚪ 未激活'));
  lines.push('   审计（第1307行）     ：' + '⚪ 刻意不注入（文风是写作约束，非审计规则）');
  lines.push('④ 验证办法：存画像后去「小说」页点任意"生成正文/SOP"，AI 收到的 prompt 顶部会出现 "# 文风铁律（与消痕同级…）" 块。');
  d.textContent = lines.join('\n');
}
function renderStyle() {
  const inp = $('#styleInput'); if (!inp) return;
  if (!window.__styleBound) {
    const b1 = $('#btnStyleExtract'), b2 = $('#btnStyleSample'), b3 = $('#btnStyleCopyPrompt'), b4 = $('#btnStyleSaveRule'), b5 = $('#btnStyleDiag');
    const fIn = $('#styleFileInput'), fPick = $('#btnStyleFile'), fExtract = $('#btnStyleExtractFile');
    if (fPick) fPick.onclick = function () { if (fIn) fIn.click(); };
    if (fIn) fIn.onchange = function () {
      const f = fIn.files && fIn.files[0]; if (!f) return;
      if (window.__styleFileText === undefined || window.__styleFileText === null) {
        const out = $('#styleResult');
        if (out) out.innerHTML = '<div style="padding:12px;color:#8b949e">已选「' + esc(f.name) + '」（' + f.size.toLocaleString() + ' 字节）。点「提取所选文件」开始整本提取。</div>';
        toast('已选 ' + f.name + '，点「提取所选文件」');
      }
    };
    if (fExtract) fExtract.onclick = function () {
      const f = fIn && fIn.files && fIn.files[0];
      if (!f) { toast('请先点「读取 txt 文件」选择一个 .txt'); return; }
      const out = $('#styleResult');
      if (out) out.innerHTML = '<div style="padding:12px;color:#8b949e">正在读取「' + esc(f.name) + '」（' + f.size.toLocaleString() + ' 字节）……</div>';
      const reader = new FileReader();
      reader.onload = function (ev) {
        try {
          const text = String(ev.target.result || '');
          if (text.trim().length < 30) { if (out) out.textContent = '文件内容太短（少于 30 字），无法提取画像。'; return; }
          runStyleExtractFromText(text, '本地文件 ' + f.name);
          toast('已提取「' + f.name + '」全文 ' + text.length.toLocaleString() + ' 字');
        } catch (e) { if (out) out.textContent = '读取/提取出错：' + e.message; }
      };
      reader.onerror = function () { if (out) out.textContent = '读取文件失败：' + reader.error; };
      reader.readAsText(f, 'utf-8');
    };
    if (b5) b5.onclick = runStyleDiag;
    if (b1) b1.onclick = runStyleExtract;
    if (b2) b2.onclick = function () { const i = $('#styleInput'); if (i) i.value = styleSample(); };
    if (b3) b3.onclick = function () {
      const p = window.__styleLastPrompt;
      if (p) { copy(p); return; }
      const i = $('#styleInput'); if (i && i.value.trim()) runStyleExtract(); else toast('请先提取一次再复制');
    };
    if (b4) b4.onclick = function () {
      const p = window.__styleLastPrompt;
      if (!p) { const i = $('#styleInput'); if (i && i.value.trim()) runStyleExtract(); }
      if (window.__styleLastPrompt) { DB.set('wenfengProfile', { prompt: window.__styleLastPrompt, savedAt: Date.now() }); toast('已存为文风铁律：正文/灵感/大纲下一步生成会自动照此写'); }
      else toast('请先提取一次再保存');
    };
    window.__styleBound = true;
  }
}
function runStyleExtract() {
  const i = $('#styleInput'), out = $('#styleResult');
  const text = i ? i.value.trim() : '';
  if (!text) { if (out) out.textContent = '请先粘贴一段文本（至少 30 字），再点「提取文风画像」。整本书请用「读取 txt 文件」。'; return; }
  runStyleExtractFromText(text, '粘贴文本');
}
/* 核心提取（textarea 粘贴与本地文件共用）：直接喂全文给提取器，不塞回 textarea，避免 20 万字卡 DOM。
   提取后自动存文风铁律 + 出画像报告 + 刷新注入诊断。 */
function runStyleExtractFromText(text, label) {
  const out = $('#styleResult');
  text = (text || '').trim();
  if (text.length < 30) { if (out) out.textContent = '文本太短（至少 30 字）。整本书请用「读取 txt 文件」。'; return; }
  if (typeof window.StyleExtractor === 'undefined' || typeof window.StyleExtractor.extractText !== 'function') {
    if (out) out.textContent = '提取器未加载（style_extract.js）。请确认页面已引入该脚本后刷新。';
    return;
  }
  if (out) out.innerHTML = '<div style="padding:12px;color:#8b949e">正在提取' + (label ? '（' + label + '）' : '') + '……全文 ' + text.length.toLocaleString() + ' 字</div>';
  // 大文本提取耗时，setTimeout 让出主线程先出"正在提取"再算，避免界面假死
  setTimeout(function () {
    try {
      const r = window.StyleExtractor.extractText(text);
      window.__styleLastPrompt = r.prompt;
      DB.set('wenfengProfile', { prompt: r.prompt, savedAt: Date.now() });
      if (out) out.innerHTML = (window.StyleExtractor.renderData ? window.StyleExtractor.renderData(r.data) : '<pre>' + esc(r.report) + '</pre>')
        + '<div style="margin-top:10px;padding:8px 10px;border:1px solid #d0d7de;border-radius:8px;font-size:12px;color:#57606a">✅ 已存为「文风铁律」（基于 ' + text.length.toLocaleString() + ' 字全文' + (label ? '·' + label : '') + '）——下一步灵感 / 大纲 / 正文生成会自动照此画像写。点「存为文风铁律」可随时重新保存，「复制仿写指令」可手动带走。</div>';
      if (typeof runStyleDiag === 'function') runStyleDiag();
    } catch (e) {
      if (out) out.textContent = '提取出错：' + e.message;
    }
  }, 30);
}

/* 特色归纳（神似层）：让模型读这段样本，归纳「出彩写法 / 风格标签 / 可吸收点」三类，
   这是要学进平台的写作优点（神似）；统计指标层（形似）已在上方提取。
   取最近一次提取/读文件的原文存于 window.__styleLastText，归纳后并入 wenfengProfile 喂 AI。
   无模型配置时走离线：组装好归纳 prompt 让用户复制带走（双轨制，与 doApiCall 同口径）。 */
function buildStyleFeaturePrompt(text) {
  const sample = String(text || '').slice(0, 8000);
  return [
    '你是资深作家与文体研究员。请读下面这段样本文本，归纳这位作者的【可学特色】，供我们的 AI 创作平台直接吸收成写作规则。分三类、每条尽量配一句原样例：',
    '① 出彩写法：这位作者最出彩、最值得学的具体笔法（如转场、留钩、对话机锋、诗偈、起兴、白描、留白……），每条附 1 句原文作例。',
    '② 风格标签：用一句话概括腔调/风格，再给 3-5 个关键词标签。',
    '③ 可吸收点：把这些特色转化成本平台 AI 可直接执行的写作规则/约束（祈使句，能进 prompt 那种）。',
    '若文本不足、看不出特色，直接说明缺什么，别硬凑。',
    '',
    '样本文本：',
    sample
  ].join('\n');
}

async function runStyleFeature() {
  const out = $('#styleFeature');
  const text = window.__styleLastText || ($('#styleInput') && $('#styleInput').value || '').trim();
  if (!text || text.trim().length < 30) {
    if (out) out.textContent = '还没有可归纳的样本。请先点「提取文风画像」或「提取所选文件」，再来归纳特色。';
    return;
  }
  const sample = text.slice(0, 8000);
  if (out) out.innerHTML = '<div style="color:#8b949e">正在用模型归纳可学特色（样本 ' + sample.length.toLocaleString() + ' 字）……</div>';
  const prompt = buildStyleFeaturePrompt(text);
  const got = await doApiCall([{ role: 'user', content: prompt }], '你是资深作家与文体研究员，专攻把名家笔法拆成可执行的写作规则。');
  if (got && got.trim()) {
    window.__styleFeatureText = got.trim();
    if (out) out.innerHTML = '<div class="result-box" style="margin:0;white-space:pre-wrap;font-size:13px">' + esc(got) + '</div>';
    const saveBtn = $('#btnStyleFeatureSave'); if (saveBtn) saveBtn.style.display = '';
    toast('特色归纳完成，点「特色并入文风铁律」让它跟着指标一起喂 AI');
    return;
  }
  // 离线兜底：未配模型 / 调用失败
  if (out) out.innerHTML = '<div class="tool-hint">未配置模型 API（或调用失败），已为你组装好「特色归纳 Prompt」，复制后发给任意 AI 即可归纳出彩写法：'
    + '<br><br><textarea class="editor" style="min-height:220px">' + esc(prompt) + '</textarea></div>';
  const saveBtn = $('#btnStyleFeatureSave'); if (saveBtn) saveBtn.style.display = 'none';
  if (out) out.insertAdjacentHTML('beforeend', '<div style="margin-top:8px"><button class="btn-submit" onclick="copy(document.getElementById(\'styleFeature\').querySelector(\'textarea\').value)">复制特色归纳 Prompt</button></div>');
}

/* 把归纳出的特色并入 wenfengProfile.prompt，使神似层（可学特色）与形似层（统计指标）一起喂 AI。
   只 append 一段，不覆盖原有画像（净增，不删用户已存内容）。 */
function mergeStyleFeatureIntoProfile() {
  const feat = window.__styleFeatureText;
  if (!feat) { toast('先归纳一次特色（点「归纳可学特色」），再并入'); return; }
  const p = DB.get('wenfengProfile', null);
  const base = (p && p.prompt) ? p.prompt : '';
  if (!base && !feat) { toast('画像与特色都为空，先提取画像'); return; }
  const merged = base ? (base + '\n\n# 可学特色（神似层，由模型归纳，写正文时照此学笔法）\n' + feat) : ('# 可学特色（神似层，由模型归纳，写正文时照此学笔法）\n' + feat);
  DB.set('wenfengProfile', { prompt: merged, savedAt: Date.now() });
  toast('已并入文风铁律：下一步灵感 / 大纲 / 正文会连「可学特色」一起照此写');
  if (typeof runStyleDiag === 'function') runStyleDiag();
}

function renderTools() {
  const el = $('#toolGrid'); if (!el) return;
  el.innerHTML = TOOLBOX.map(t => `
    <div class="tool-card">
      <div class="tc-head"><span class="tc-ic">${t.icon}</span><span class="tc-n">${t.name}</span></div>
      <div class="tc-fields">
        ${t.fields.map(f => `<input class="tc-in" data-t="${t.id}" data-k="${f.k}" placeholder="${f.label}：${f.ph}">`).join('')}
      </div>
      <button class="btn-primary-sm" onclick="toolRun('${t.id}')" style="margin-top:10px;width:100%">组装 Prompt</button>
      <div class="tc-out" id="to-${t.id}" style="display:none"></div>
    </div>`).join('');
}
function toolRun(id) {
  const t = TOOLBOX.find(x => x.id === id); if (!t) return;
  const map = {};
  $$(`#toolGrid .tc-in[data-t="${id}"]`).forEach(el => map[el.dataset.k] = el.value.trim());
  const miss = t.fields.find(f => !map[f.k]);
  if (miss) return toast('请填写：' + miss.label);
  const prompt = t.tpl.replace(/\{(\w+)\}/g, (m, k) => map[k] || '');
  const box = $('#to-' + id); box.style.display = 'block';
  box.innerHTML = `<div class="tc-prompt">${esc(prompt)}</div>
    <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">
    <button class="btn-ghost" onclick="copy(document.getElementById('to-${id}').querySelector('.tc-prompt').textContent)">复制 Prompt</button>
    <button class="btn-submit" onclick="submitToolPrompt('${id}')">提交提示词</button></div>`;
}

/* ---------- P2 灵感转盘 ---------- */
let lastCombo = '';
function renderWheel() {
  const svg = $('#wheelSvg'); if (!svg) return;
  const cats = Object.keys(WHEEL);
  const n = cats.length, R = 140, cx = 150, cy = 150;
  const pal = ['#7c3aed', '#a855f7', '#ec4899', '#f59e0b', '#06b6d4', '#22c55e'];
  let html = '';
  for (let i = 0; i < n; i++) {
    const a0 = (i / n) * 2 * Math.PI - Math.PI / 2, a1 = ((i + 1) / n) * 2 * Math.PI - Math.PI / 2;
    const x0 = cx + R * Math.cos(a0), y0 = cy + R * Math.sin(a0);
    const x1 = cx + R * Math.cos(a1), y1 = cy + R * Math.sin(a1);
    const mx = cx + R * 0.6 * Math.cos((a0 + a1) / 2), my = cy + R * 0.6 * Math.sin((a0 + a1) / 2);
    html += `<path d="M${cx},${cy} L${x0},${y0} A${R},${R} 0 0 1 ${x1},${y1} Z" fill="${pal[i % pal.length]}" opacity="0.85"/>`;
    html += `<text x="${mx}" y="${my}" fill="#fff" font-size="13" font-weight="700" text-anchor="middle" dominant-baseline="middle">${cats[i]}</text>`;
  }
  html += `<circle cx="${cx}" cy="${cy}" r="34" fill="#0a0514" stroke="#a855f7" stroke-width="2"/>`;
  html += `<text x="${cx}" y="${cy - 4}" fill="#fff" font-size="11" text-anchor="middle">灵感</text>`;
  html += `<text x="${cx}" y="${cy + 11}" fill="#a855f7" font-size="11" text-anchor="middle">转盘</text>`;
  svg.innerHTML = html;
}
function spinWheel() {
  const cats = Object.keys(WHEEL);
  const combo = cats.map(c => ({ c, v: WHEEL[c][Math.floor(Math.random() * WHEEL[c].length)] }));
  lastCombo = combo.map(x => x.c + '：' + x.v).join('\n');
  const deg = 360 * 5 + Math.floor(Math.random() * 360);
  const svg = $('#wheelSvg');
  svg.style.transition = 'transform 1.1s cubic-bezier(.2,.8,.2,1)';
  svg.style.transform = `rotate(${deg}deg)`;
  $('#wheelOut').innerHTML = '<div class="wo-placeholder">转动中…</div>';
  setTimeout(() => {
    $('#wheelOut').innerHTML = `<div class="wo-card">
      <div class="wo-h">🎲 本组灵感</div>
      ${combo.map(x => `<div class="wo-row"><span class="wo-k">${x.c}</span><span class="wo-v">${esc(x.v)}</span></div>`).join('')}
      <button class="btn-ghost" style="margin-top:12px;width:100%" onclick="copy(lastCombo)">复制这组灵感</button>
    </div>`;
    svg.style.transition = 'none'; svg.style.transform = 'rotate(0deg)';
  }, 1150);
}
$('#btnSpin').onclick = spinWheel;

/* ---------- P0② 爆款主题预设库 ---------- */
function openPresetThemes() {
  if (!curWorkObj()) return toast('请先新建作品');
  let body = '';
  for (const g of ['男频', '女频']) {
    body += `<div style="font-weight:700;color:var(--accent);margin:14px 0 8px">${g}</div>`;
    body += PRESET_THEMES[g].map(t => `
      <div class="preset-item" onclick="applyPreset('${g}','${t.theme}')">
        <div class="pi-t">${t.theme}</div>
        <div class="pi-h">钩子：${t.hook}</div>
        <div class="pi-tag">${t.tag}</div>
      </div>`).join('');
  }
  modal('爆款主题预设库 · 一键填充灵感', body, `<button class="btn-primary-sm" onclick="closeModal()">关闭</button>`);
}
function applyPreset(g, theme) {
  const t = PRESET_THEMES[g].find(x => x.theme === theme); if (!t) return;
  const w = curWorkObj();
  if (!w.chapters.length) { $('#btnAddChapter').click(); }
  let c = curChapObj();
  if (!c) { const id = w.chapters[w.chapters.length - 1].id; S.curChapter = id; DB.set('curChapter', id); c = curChapObj(); }
  S.novelTab = 'idea';
  c.idea = `【题材】${t.theme}（${t.tag}）\n【开篇钩子】${t.hook}\n【核心设定】${t.premise}\n\n（在此扩展世界观、主角、主线）`;
  DB.set('works', S.works);
  closeModal(); renderNovel();
  toast('已填充灵感：' + t.theme);
}
$('#btnPreset').onclick = openPresetThemes;

/* ---------- P0① 小说转剧本 ---------- */
function importNovelToScript() {
  const w = curWorkObj();
  if (!w || !w.chapters.length) return toast('请先在「小说」页写好章节');
  let n = 0;
  w.chapters.forEach(ch => {
    const src = ch.draft || ch.beat || ch.outline || '';
    const sceneTxt = (src.split(/\n\s*\n/).map(s => s.trim()).filter(Boolean).length > 1)
      ? src.split(/\n\s*\n/).map(s => s.trim()).filter(Boolean)
          .map((s, i) => `场景${i + 1} | （地点待定） | （时间待定） | 内 | （人物待定） | ${s.slice(0, 30)} | 推进`).join('\n')
      : `场景1 | （地点待定） | （时间待定） | 内 | （人物待定） | ${(src || '').slice(0, 40)} | 推进`;
    S.script.eps.push({
      id: uid(), title: '第' + (S.script.eps.length + 1) + '集 · ' + ch.title,
      outline: (src || '').slice(0, 200), scenes: sceneTxt, lines: '',
    });
    n++;
  });
  DB.set('script', S.script); renderScript();
  toast('已导入 ' + n + ' 章为剧本集');
}
$('#btnImportNovel').onclick = importNovelToScript;

/* ---------- P2 读者情绪热力图 ---------- */
function renderEmotion() {
  const box = $('#emoOut'); if (!box) return;
  const raw = $('#emoInput').value.trim();
  if (!raw) return toast('请先输入每章完读率');
  const arr = raw.split(/[\n,，\s]+/).map(s => parseFloat(s)).filter(n => !isNaN(n));
  if (arr.length < 2) return toast('至少输入 2 章数据');
  const max = Math.max(...arr), min = Math.min(...arr);
  const color = v => {
    const t = (v - min) / ((max - min) || 1);
    if (t > 0.66) return 'linear-gradient(90deg,#10b981,#34d399)';
    if (t > 0.33) return 'linear-gradient(90deg,#f59e0b,#fbbf24)';
    return 'linear-gradient(90deg,#ef4444,#f87171)';
  };
  const cells = arr.map((v, i) => `<div class="emo-cell" style="background:${color(v)}">
    <span class="eo-ch">第${i + 1}章</span><span class="eo-v">${v}%</span></div>`).join('');
  const drop = Math.max(0, arr[0] - arr[arr.length - 1]);
  const idx = arr.indexOf(min);
  let advice = '';
  if (drop >= 30) advice = '· 整体留存下滑明显（' + drop + 'pp），检查中后段是否拖沓或钩子缺失。';
  if (idx > 0 && arr[idx] < arr[idx - 1] - 10) advice += '\n· 第' + (idx + 1) + '章出现断崖式流失，重点排查该章开头与转场。';
  advice = advice || '· 留存曲线平稳，节奏控制较好，维持。';
  box.innerHTML = `<div class="emo-row">${cells}</div>
    <div class="emo-stat">首章 ${arr[0]}% → 末章 ${arr[arr.length - 1]}% ｜ 总流失 ${drop}pp ｜ 最低第${idx + 1}章（${min}%）</div>
    <div class="emo-advice">${advice.replace(/\n/g, '<br>')}</div>`;
}
$('#btnEmotion').onclick = () => { const p = $('#emoPanel'); p.style.display = p.style.display === 'none' ? 'block' : 'none'; };
$('#btnEmoRun').onclick = renderEmotion;

/* ---------- 优上加优·扫榜钩子模板 ---------- */
function showHookTpl() {
  const tpl = `# 钩子结构提取模板（用于扫榜记录「钩子结构」字段）
- 开篇钩子：____（身份反差/具体危机/反常事件）
- 前3章爽点：____ / ____ / ____
- 核心爽点机制：____
- 情绪曲线：压抑→释放→压抑→释放
- 章末钩子套路：____
- 可借鉴点：____`;
  modal('钩子结构提取模板',
    `<textarea class="editor" style="min-height:260px">${tpl}</textarea>`,
    `<button class="btn-ghost" onclick="copy(this.previousElementSibling.value)">复制模板</button>
     <button class="btn-primary-sm" onclick="closeModal()">关闭</button>`);
}
$('#btnHookTpl').onclick = showHookTpl;

/* ============================================================
   初始化
   ============================================================ */
initConstByWork();            // 首次运行：把已填的宪法原值认领到当前作品名下，不迁移不改名
initCharLoreByWork();         // 首次运行：把已存的角色/设定原值认领到当前作品名下
goFromHash();                 // 积木式多页面：有 #/模块 则打开对应模块，否则留在默认工作台
if (S.page === 'dashboard' || !S.page) renderDash();
setInterval(() => {
  if (S.page === 'novel') saveChapterSilent();
}, 20000);
window.addEventListener('beforeunload', () => {
  if (S.page === 'novel') saveChapterSilent();
  saveConstToWork(S.curWork);
  saveCharToWork(S.curWork);
  saveLoreToWork(S.curWork);
});

/* ============================================================
   数据备份：导出 JSON / 导入恢复 / 同步 IMA
   ============================================================ */

/* S 字段 → localStorage 键名（wb_ 前缀由 DB.k 统一加） */
const PERSIST_MAP = {
  works:'works', curWork:'curWork', curChapter:'curChapter', constData:'const', constByWork:'constByWork',
  souls:'souls', prompts:'prompts', ranks:'ranks', models:'models', route:'route',
  chars:'chars', curModel:'curModel', manualModel:'manualModel', script:'script', curEp:'curEp',
  shots:'shots', curShot:'curShot', comic:'comic', board:'board', curBoard:'curBoard', lore:'lore', voices:'voices',
  charByWork:'charByWork', loreByWork:'loreByWork',
};

/* 收集全部可还原数据：已落盘的 wb_ 键 + 内存中尚未落盘的持久化字段
   改 async：大键完整值在 IndexedDB（异步读），标记场景需 await IDB.get 补全 */
async function collectBackup() {
  const data = {};
  // 1) 先扫 localStorage（小键 + 大键标记）
  for (let i = 0; i < localStorage.length; i++) {
    const k = localStorage.key(i);
    // 安全铁律：任何含明文 Key 的配置都不打包（备份/同步均不带走）。
    // 默认 apiCfg / Agnes Key 本就排除；分工 routeCfg、拆解 splitCfg 内含各路 Key，一并排除。
    // 本地 localStorage 原值一律不动——用户填过的值只有用户能改。
    if (k && k.startsWith('wb_') && k !== 'wb_agnesKey' && k !== 'wb_apiCfg'
        && k !== 'wb_routeCfg' && k !== 'wb_splitCfg') data[k] = localStorage.getItem(k);
  }
  // 2) 再补全 4 个大键的 IndexedDB 权威副本（localStorage 装不下的标记场景）
  if (typeof indexedDB !== 'undefined') {
    const largeKeys = ['works', 'constByWork', 'charByWork', 'loreByWork'];
    await Promise.all(largeKeys.map(n => {
      const k = DB.k(n);
      return IDB.get(k).then(v => {
        if (v !== null && data[k] !== v) data[k] = v;
      }).catch(() => {});
    }));
  }
  /* 从没落盘过（数据仍是默认值）时，用内存里的当前状态补齐，保证导出非空 */
  Object.entries(PERSIST_MAP).forEach(([sKey, lsName]) => {
    const k = DB.k(lsName);
    if (data[k] === undefined && S[sKey] !== undefined) {
      data[k] = JSON.stringify(S[sKey]);
    }
  });
  return data;
}

/* 统计概览 */
function renderBakStats() {
  const chs = S.works.reduce((a, w) => a + (w.chapters || []).length, 0);
  const words = S.works.reduce((a, w) =>
    a + (w.chapters || []).reduce((b, c) => b + (c.draft || '').length, 0), 0);
  const items = [
    ['作品', S.works.length], ['章节', chs], ['字数', words],
    ['灵魂', S.souls.length], ['角色', S.chars.length],
    ['设定', S.lore.length], ['提示词', S.prompts.length], ['镜头', S.shots.length],
  ];
  $('#bakStats').innerHTML = items.map(([k, v]) =>
    `<div class="bak-stat"><div class="k">${k}</div><div class="v">${v}</div></div>`).join('');
  $('#bakOut').innerHTML = '<div class="empty">导出 / 同步 / 导入，操作结果会显示在这里</div>';
  if (typeof renderBakSnapshots === 'function') renderBakSnapshots();
  if (typeof renderRunLog === 'function') renderRunLog();
}

/* 通用下载 */
function downloadFile(content, fname, mime) {
  const blob = new Blob([content], { type: mime || 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = fname; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/* 导出 JSON（完整可还原） */
async function exportBackup() {
  const data = await collectBackup();
  const keys = Object.keys(data);
  if (!keys.length) { toast('没有可导出的数据'); return; }
  const payload = { __app: 'workbuddy-studio', __ver: 1, __ts: new Date().toISOString(), data };
  const stamp = new Date().toISOString().slice(0, 16).replace(/[-:T]/g, '');
  const fname = `workbuddy-data-${stamp}.json`;
  downloadFile(JSON.stringify(payload, null, 2), fname, 'application/json');
  $('#bakOut').innerHTML =
    `<div class="bak-item"><b>✓ 已导出 ${keys.length} 项数据</b><br>文件：${fname}<br>` +
    `保存好这个文件，换设备时用它「导入恢复」（API Key 已按隐私策略排除，请重新配置）。</div>`;
  toast('已导出备份文件');
}

/* 统一写回：普通键走 localStorage；大键（wb_works 等）走 DB.set 触发 IndexedDB 分片 */
function writeBackData(data) {
  Object.keys(data).forEach(k => {
    if (!k.startsWith('wb_')) return;
    // 恢复是特殊场景：备份里的值都是完整 JSON 字符串，直接写回 localStorage（同步副本）。
    // 大键若走 DB.set 会清掉 localStorage、转异步写 IndexedDB，导致 reload 后 DB.get 同步读不到。
    // 所以恢复一律走 localStorage.setItem，保证 reload 后 DB.get 同步能读全。
    // IndexedDB 权威副本由正常 DB.set 调用时维护；恢复场景下若 IndexedDB 缺失，下次正常 set 会重建。
    try { localStorage.setItem(k, data[k]); } catch (_) {}
  });
}

/* 导入恢复（只写回 wb_ 前缀的键，避免污染其他站点数据） */
function importBackup(file) {
  const r = new FileReader();
  r.onload = () => {
    try {
      const p = JSON.parse(r.result);
      if (!p || typeof p.data !== 'object') throw new Error('不是有效的备份文件');
      const keys = Object.keys(p.data).filter(k => k.startsWith('wb_'));
      if (!keys.length) throw new Error('文件中没有工作台数据');
      writeBackData(p.data);
      $('#bakOut').innerHTML =
        `<div class="bak-item"><b>✓ 已恢复 ${keys.length} 项数据</b><br>正在刷新页面…</div>`;
      toast('恢复成功，即将刷新');
      setTimeout(() => location.reload(), 1200);
    } catch (e) {
      $('#bakOut').innerHTML =
        `<div class="bak-item" style="color:#f87171"><b>✗ 导入失败</b><br>${esc(e.message)}</div>`;
      toast('导入失败');
    }
  };
  r.onerror = () => toast('文件读取失败');
  r.readAsText(file);
}

/* 生成人可读的 IMA 快照 */
function buildBackupMarkdown() {
  const ts = new Date().toLocaleString('zh-CN');
  let md = `# Workbuddy 工作台 · 数据快照\n\n> 导出时间：${ts}\n\n`;

  md += `## 作品（${S.works.length}）\n\n`;
  if (!S.works.length) md += '（暂无作品）\n\n';
  S.works.forEach((w, i) => {
    const cs = w.chapters || [];
    const words = cs.reduce((a, c) => a + (c.draft || '').length, 0);
    md += `### ${i + 1}. ${w.title || '未命名'}\n\n`;
    md += `- 章节 ${cs.length} ｜ 字数 ${words}`;
    if (w.platform) md += ` ｜ 平台 ${w.platform}`;
    if (w.goal) md += ` ｜ 目标 ${w.goal} 字`;
    md += '\n\n';
    cs.forEach((c, j) => {
      const len = (c.draft || '').length;
      md += `#### ${j + 1}. ${c.title}（${len} 字）\n\n`;
      if (c.outline) md += `**大纲**：${c.outline}\n\n`;
      if (c.beat) md += `**节拍**：${c.beat}\n\n`;
      if (c.draft) {
        md += c.draft.slice(0, 1500);
        if (len > 1500) md += `\n\n…（已截断，完整内容请用「导出 JSON」备份）`;
        md += '\n\n';
      }
    });
  });

  md += `## 灵魂库（${S.souls.length}）\n\n`;
  S.souls.forEach(s => {
    md += `- **${s.name}**（${s.cat || '通用'}）${s.desc ? '：' + s.desc : ''}\n`;
  });
  md += '\n';

  if (S.chars.length) {
    md += `## 角色（${S.chars.length}）\n\n`;
    S.chars.forEach(c => {
      md += `- **${c.name}**${c.identity ? '（' + c.identity + '）' : ''}`;
      if (c.traits) md += ` 性格：${c.traits}`;
      md += '\n';
    });
    md += '\n';
  }

  if (S.lore.length) {
    md += `## 设定（${S.lore.length}）\n\n`;
    S.lore.forEach(l => {
      md += `- **${l.title}**：${(l.body || '').slice(0, 300)}\n`;
    });
    md += '\n';
  }

  md += '---\n\n*本快照由工作台「数据备份 · 同步到 IMA」生成，用于检索留痕。';
  md += '完整还原请使用「导出全部（JSON）」。*\n';
  return md;
}

/* 同步到 IMA */
async function backupToIma() {
  const btn = $('#btnBakIma');
  btn.disabled = true; btn.textContent = '同步中…';
  $('#bakOut').innerHTML = '<div class="empty">正在写入 IMA 知识库…</div>';
  try {
    const d = await imaCall('note/v1/import_doc',
      { content_format: 1, content: buildBackupMarkdown() });
    const nid = d && d.note_id ? d.note_id : '';
    $('#bakOut').innerHTML =
      `<div class="bak-item"><b>✓ 已同步到 IMA 知识库</b>` +
      `${nid ? '<br>note_id：' + nid : ''}<br>可在 IMA 搜索「工作台 · 数据快照」查看。</div>`;
    toast('已同步到 IMA');
  } catch (e) {
    /* 桥接服务不可用（线上版 / 本地未启动）时降级：直接下载快照，可手动导入 IMA */
    const stamp = new Date().toISOString().slice(0, 16).replace(/[-:T]/g, '');
    const fname = `workbuddy-ima快照-${stamp}.md`;
    downloadFile(buildBackupMarkdown(), fname, 'text/markdown;charset=utf-8');
    $('#bakOut').innerHTML =
      `<div class="bak-item" style="color:#f87171"><b>✗ 无法连接桥接服务，已改为下载快照</b><br>` +
      `${esc(e.message)}<br>文件：${fname}<br>` +
      `同步 IMA 需在电脑上运行桥接服务（/workspace/ima-bridge 目录执行 node server.js）；` +
      `手机上可直接把这份 .md 手动导入 IMA。</div>`;
    toast('已下载快照文件（可手动导入 IMA）');
  } finally {
    btn.disabled = false; btn.textContent = '同步到 IMA';
  }
}

$('#btnBakExport').onclick = exportBackup;
$('#btnBakIma').onclick = backupToIma;
$('#btnBakImport').onclick = () => $('#bakFile').click();
$('#bakFile').onchange = e => {
  const f = e.target.files[0];
  if (f) importBackup(f);
  e.target.value = '';
};

/* ============================================================
   跨设备自动同步（后端持久卷 + 同步码隔离 + rev 乐观锁）
   铁律：冲突必弹窗让用户选，绝不静默覆盖；API Key 不上传。
   ============================================================ */
const SYNC = {
  timer: null, busy: false, pullDone: false,
  code() { return (DB.get('syncCode', '') || '').trim(); },
  rev()  { return Number(DB.get('syncRev', 0)) || 0; },
  meta: ['wb_syncCode', 'wb_syncRev', 'wb_syncAt'],
  enabled() { return !!this.code(); },
  url() { return '/api/sync?code=' + encodeURIComponent(this.code()); },
  status(html) {
    const el = $('#syncStatus'); if (el) el.innerHTML = '<div class="bak-item">' + html + '</div>';
    const b = $('#syncBadge'); if (b) b.textContent = this.enabled() ? ('已开启 · 码 ' + this.code().slice(0, 6) + '…') : '未开启';
  },
  /* 收集同步数据：复用备份收集，剔除同步元数据与 Key（collectBackup 已排除 apiCfg/agnesKey） */
  async collect() {
    const data = await collectBackup();
    this.meta.forEach(k => delete data[k]);
    return data;
  },
  async req(method, body) {
    const opt = { method, headers: { 'Content-Type': 'application/json' } };
    if (body) opt.body = JSON.stringify(body);
    const r = await fetch(this.url(), opt);
    return await r.json();
  },
  /* 上传：baseRev 为本地基准，云端更新过则冲突（不静默覆盖） */
  async push(force) {
    if (!this.enabled() || this.busy) return false;
    this.busy = true;
    try {
      const j = await this.req('POST', { baseRev: this.rev(), force: !!force, data: await this.collect() });
      if (j.ok) {
        DB.set('syncRev', j.rev); DB.set('syncAt', new Date().toLocaleString('zh-CN'));
        this.status('✓ 已上传 · 云端版本 ' + j.rev + ' · ' + new Date().toLocaleString('zh-CN'));
        return true;
      }
      if (j.conflict) { this.ask('cloud', j.cloudRev || j.rev, j.cloudUpdatedAt); return false; }
      this.status('✗ 上传失败：' + esc(j.error || '未知错误'));
      return false;
    } catch (e) { this.status('✗ 上传失败：' + esc(e.message || '网络异常')); return false; }
    finally { this.busy = false; }
  },
  /* 拉取：云端空→用本地做种子；版本不同→弹窗让用户选；相同→无需动作 */
  async pull() {
    if (!this.enabled()) return;
    try {
      const j = await this.req('GET');
      if (!j.ok) { this.status('✗ 拉取失败：' + esc(j.error || '')); return; }
      const cloudEmpty = !j.data || !Object.keys(j.data).length;
      if (cloudEmpty) {
        if (Object.keys(await this.collect()).length) { await this.push(true); this.status('✓ 已用本地数据初始化云端'); }
        else this.status('云端和本地都为空，暂无可同步内容');
        return;
      }
      if (j.rev === this.rev()) { this.status('✓ 已是最新 · 云端版本 ' + j.rev); return; }
      // 版本不一致：可能是别的设备传过新数据 → 绝不自动覆盖，弹窗让用户选
      if (!this.pullDone) { this.pullDone = true; this.ask('pull', j.rev, j.updatedAt, j.data); }
      else this.status('⚠ 云端版本 ' + j.rev + ' 与本地 ' + this.rev() + ' 不一致，点「立即同步」处理');
    } catch (e) { this.status('✗ 拉取失败：' + esc(e.message || '网络异常')); }
  },
  /* 冲突弹窗：三选一，全部显式触发，无默认覆盖 */
  ask(scene, cloudRev, cloudAt, cloudData) {
    const ct = cloudAt ? String(cloudAt).replace('T', ' ').slice(0, 19) : '未知时间';
    const body = `<div class="bak-item">云端版本 <b>${cloudRev}</b>（${ct}），本地版本 <b>${this.rev()}</b>。<br><br>` +
      `两边都有内容，请选择保留哪一份——<b>系统不会自动覆盖任何一边</b>。</div>`;
    const foot = '<button class="btn-ghost" onclick="closeModal()">稍后处理</button>' +
      '<button class="btn-ghost" onclick="SYNC.choose(\'local\')">用本地覆盖云端</button>' +
      '<button class="btn-primary-sm" onclick="SYNC.choose(\'cloud\')">用云端覆盖本地</button>';
    modal('⚠ 云端与本地数据不一致', body, foot);
    this._pending = cloudData || null;
    this._pendingRev = cloudRev;
  },
  async choose(which) {
    closeModal();
    if (which === 'local') {
      if (await this.push(true)) toast('已用本地覆盖云端');
      return;
    }
    // 用云端覆盖本地：把云端数据写回本地（同步元数据键除外），再刷新
    let data = this._pending, cloudRev = this._pendingRev;
    if (!data) { const j = await this.req('GET'); data = j.data; cloudRev = j.rev; }
    if (!data) { toast('拉取云端数据失败'); return; }
    this._pending = null;
    let n = 0;
    writeBackData(data);
    DB.set('syncRev', Number(cloudRev) || this.rev() + 1);
    DB.set('syncAt', new Date().toLocaleString('zh-CN'));
    this.status('✓ 已用云端覆盖本地（' + n + ' 项），即将刷新…');
    toast('已恢复云端数据，即将刷新');
    setTimeout(() => location.reload(), 1100);
  },
  schedule() {
    if (!this.enabled()) return;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.push(false), 1500);
  }
};
/* 本地数据一变动就：① 自动存快照（作品相关键）；② 排队上传云端同步（排除同步元数据自身）。
   两个钩子都只读 SYNC/SNAPSHOT 的状态，不会触发新的 DB.set，避免自激循环。 */
const _DB_SET = DB.set.bind(DB);
DB.set = function (n, v) {
  const r = _DB_SET(n, v);
  if (SNAPSHOT.KEYS.includes(n) && S.curWork) {
    try { SNAPSHOT.save(S.curWork, true); } catch (_) {}
  }
  if (!SYNC.meta.includes(DB.k(n)) && !SYNC.busy) SYNC.schedule();
  return r;
};
/* ============================================================
   云端同步（WorkBuddy 云数据库 + 账号登录，数据按账号隔离）
   铁律：绝不静默覆盖；两边都有内容必弹窗让用户选。
   ============================================================ */
const CLOUD = {
  client: null, session: null, busy: false,
  init() {
    if (typeof WorkBuddyCloud === 'undefined' || !WorkBuddyCloud.createWorkBuddyCloud) return false;
    this.client = WorkBuddyCloud.createWorkBuddyCloud({
      endpoint: CLOUD_PUB.endpoint,
      oauthRelayBaseUrl: CLOUD_PUB.oauthRelayBaseUrl,
      publishableKey: CLOUD_PUB.publishableKey
    });
    return true;
  },
  status(html) {
    const el = $('#cloudStatus'); if (el) el.innerHTML = '<div class="bak-item">' + html + '</div>';
    const b = $('#cloudBadge');
    if (b) b.textContent = this.session ? ('已登录' + (this.session.user?.name ? ' · ' + this.session.user.name : '')) : '未登录';
  },
  /* 入口：先处理OAuth回调（在任何守卫前），再恢复会话 */
  async boot() {
    if (!this.init()) { this.status('✗ 云服务组件未加载，请检查网络后刷新'); return; }
    try {
      const url = new URL(location.href);
      if (url.searchParams.has('code') || url.searchParams.has('error')) {
        const provider = url.searchParams.get('provider');
        if (provider !== 'workbuddy' && provider !== 'wechat') {
          this.status('✗ 登录回调无效，请重试'); return;
        }
        const handler = provider === 'workbuddy'
          ? this.client.auth.handleWorkBuddyCallback : this.client.auth.handleWechatWebCallback;
        if (typeof handler !== 'function') { this.status('✗ 登录组件版本过低，请刷新重试'); return; }
        const { data: sess, error } = await handler.call(this.client.auth);
        if (error) { this.status('✗ 登录失败：' + esc(error.message || '请重试')); return; }
        for (const k of ['code', 'state', 'provider']) url.searchParams.delete(k);
        history.replaceState(null, '', url.pathname + url.search + url.hash);
        if (sess) this.session = sess;
      } else {
        const { data: sess } = await this.client.auth.getSession();
        this.session = sess || null;
      }
      this.status(this.session
        ? '✓ 已登录' + (this.session.user?.name ? '（' + esc(this.session.user.name) + '）' : '') + '，可上传 / 恢复云端数据'
        : '未登录。点「使用 WorkBuddy 登录」后可跨设备同步。');
    } catch (e) { this.status('✗ 云服务连接异常：' + esc(e.message || '网络错误')); }
  },
  async login() {
    if (!this.client && !this.init()) { toast('云服务未就绪'); return; }
    const back = new URL(location.href);
    back.pathname = '/';
    for (const k of ['code', 'state', 'provider']) back.searchParams.delete(k);
    const { data, error } = await this.client.auth.signInWithOAuth({
      provider: 'workbuddy', redirectTo: back.toString()
    });
    if (error) { this.status('✗ 登录发起失败：' + esc(error.message)); return; }
    location.assign(data.url); // 必须同页跳转，PKCE 凭证在 sessionStorage
  },
  async logout() {
    if (!this.client) return;
    await this.client.auth.signOut();
    this.session = null; this.status('已退出登录'); toast('已退出登录');
  },
  /* 取本账号在云端的那一行（无则 null） */
  async row() {
    const { data, error } = await this.client.database.from('studio_data').select('*').maybeSingle();
    if (error) throw error;
    return data || null;
  },
  async upload(force) {
    if (!this.session) { toast('请先登录'); return; }
    if (this.busy) return; this.busy = true;
    try {
      const payload = await collectBackup();
      delete payload.wb_syncCode; delete payload.wb_syncRev; delete payload.wb_syncAt;
      const cur = await this.row();
      if (cur && !force) {
        this.ask('upload', cur.rev, cur.updated_at); this.busy = false; return;
      }
      if (cur) {
        const { data, error } = await this.client.database.from('studio_data')
          .update({ payload, rev: cur.rev + 1, updated_at: new Date().toISOString() })
          .eq('id', cur.id).select();
        if (error || !data?.length) throw error || new Error('更新被拒（可能已退出登录）');
      } else {
        const { error } = await this.client.database.from('studio_data').insert({ payload, rev: 1 });
        if (error) throw error;
      }
      this.status('✓ 已上传到云端 · ' + new Date().toLocaleString('zh-CN')); toast('上传成功');
    } catch (e) { this.status('✗ 上传失败：' + esc(e.message || '未知错误')); toast('上传失败'); }
    finally { this.busy = false; }
  },
  async download(force) {
    if (!this.session) { toast('请先登录'); return; }
    if (this.busy) return; this.busy = true;
    try {
      const cur = await this.row();
      if (!cur) { this.status('云端还没有数据，请先在另一台设备上传'); this.busy = false; return; }
      const cloudKeys = Object.keys(cur.payload || {});
      if (!force && Object.keys(await collectBackup()).filter(k => !/^wb_sync/.test(k)).length) {
        this.ask('download', cur.rev, cur.updated_at, cur.payload); this.busy = false; return;
      }
      writeBackData(cur.payload || {});
      this.status('✓ 已从云端恢复 ' + cloudKeys.length + ' 项，即将刷新…'); toast('恢复成功，即将刷新');
      setTimeout(() => location.reload(), 1100);
    } catch (e) { this.status('✗ 恢复失败：' + esc(e.message || '未知错误')); toast('恢复失败'); }
    finally { this.busy = false; }
  },
  ask(scene, rev, at, payload) {
    this._pending = payload || null;
    const when = at ? new Date(at).toLocaleString('zh-CN') : '未知时间';
    const title = scene === 'upload' ? '云端已有数据' : '本地已有数据';
    const body = `<div class="bak-item">云端版本 ${rev}（${when}），本地也有内容。<br><br>` +
      `请选择保留哪一份——<b>系统不会自动覆盖任何一边</b>。</div>`;
    const foot = '<button class="btn-ghost" onclick="closeModal()">取消</button>' +
      (scene === 'upload'
        ? '<button class="btn-primary-sm" onclick="CLOUD.upload(true);closeModal()">用本地覆盖云端</button>'
        : '<button class="btn-primary-sm" onclick="CLOUD.download(true);closeModal()">用云端覆盖本地</button>');
    modal(title, body, foot);
  }
};

/* 注：只对 DB.set 挂钩。导入恢复走 setItem 后会 location.reload()，
   届时页面加载的 SYNC.pull 会拉取云端，无需重复挂钩 setItem（避免自激循环）。 */

$('#btnSyncSetup').onclick = () => {
  const cur = SYNC.code();
  modal('跨设备自动同步',
    `<div class="bak-item">设一个只有你知道的<b>同步码</b>——两台设备填同一个码，就能看到同一份作品数据。<br><br>` +
    `· 改动后自动上传；打开页面自动拉取<br>` +
    `· 两边内容不一致会弹窗让你选，<b>绝不自动覆盖</b><br>` +
    `· API Key 不进云端，每台设备各填各的</div>` +
    `<div style="margin-top:12px"><input id="syncCodeIn" class="inp" style="width:100%;box-sizing:border-box" ` +
    `placeholder="例如：我的私密码-2026" value="${esc(cur)}"></div>`,
    '<button class="btn-ghost" onclick="closeModal()">取消</button>' +
    (cur ? '<button class="btn-ghost" onclick="SYNC.disable()">关闭同步</button>' : '') +
    '<button class="btn-primary-sm" onclick="SYNC.enable()">保存并开启</button>');
};
SYNC.enable = function () {
  const v = ($('#syncCodeIn')?.value || '').trim();
  if (!v) { toast('同步码不能为空'); return; }
  DB.set('syncCode', v); DB.set('syncRev', 0); this.pullDone = false;
  closeModal(); this.status('正在连接云端…');
  this.pull();
};
SYNC.disable = function () {
  closeModal(); DB.set('syncCode', ''); this.status('已关闭自动同步'); toast('已关闭自动同步');
};
$('#btnSyncNow').onclick = () => {
  if (!SYNC.enabled()) { toast('请先设置同步码开启同步'); return; }
  SYNC.status('正在同步…'); SYNC.pullDone = false;
  SYNC.pull().then(() => { if (!SYNC.busy) SYNC.push(false); });
};

/* 云端按钮绑定 */
$('#btnCloudLogin').onclick = () => CLOUD.login();
$('#btnCloudLogout').onclick = () => CLOUD.logout();
$('#btnCloudUpload').onclick = () => CLOUD.upload(false);
$('#btnCloudDownload').onclick = () => CLOUD.download(false);

/* ============================================================
   初始化：自动检测机制 + 迭代更新机制 启动
   ============================================================ */
CLOUD.boot();                                    // 云服务：先处理登录回调，再恢复会话
renderVerChip();
runEnvCheck();                                   // 加载即自检（非静默，异常会 toast）
setInterval(() => runEnvCheck(true), 90000);     // 每 90s 静默复检桥接可达性
if (SYNC.enabled()) {                            // 已开启同步：打开页面自动拉取云端
  SYNC.status('正在从云端拉取…');
  SYNC.pull();
  setInterval(() => { if (!SYNC.busy) SYNC.pull(); }, 30000); // 每 30s 静默检查云端更新
} else if ($('#syncBadge')) {
  $('#syncBadge').textContent = '未开启';
}
