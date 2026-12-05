#!/usr/bin/env js
/* =====================================================================
 * style_extract.js —— 文风提取器（浏览器版，零依赖）
 * 从任意中文文本提取五个维度：句法 / 用词 / 节奏 / 手感 / 文风
 * 零依赖，可在浏览器直接运行，也可作为平台侧的工具嵌入。
 * 指标口径与 style_extractor.py（Python 版）完全一致（说人话经验代理量）。
 * ===================================================================== */
(function () {
  'use strict';

  /* ===================== 常量与经验词表 ===================== */
  var HAN = /[\u4e00-\u9fff]/g;

  var WENYAN_XUCI = new Set('之乎者也矣焉哉其乃于以而则虽然故夫盖殆岂耶欤兮耳尔汝彼斯兹若使假设诚信果苟');
  var BAIHUA_XUCI = new Set('的了着过吗呢吧啊呀哦嗯嘛么咋什么这是个们儿子');
  var YUQI_CI = new Set('啊呀呢吧吗么矣乎哉焉耳耶欤噫呜呼嗟乎罢了则个');
  var SEEK_GAI = new Set('红白黑青绿黄蓝紫金银翠碧苍素玄赤丹朱粉黛绛绯褐灰破烂精美华丽朴素崭新陈旧斑驳杂乱整齐干净肮脏苍白红润清秀丑陋柔和安详慈祥严峻憔悴瘦削丰满魁梧矮小高大明亮昏暗幽深通透闪烁晶莹剔透雪白漆黑通红金黄碧绿鲜艳素净淡雅浓艳');
  var VISUAL_WORDS = ['目光', '脸色', '笑容', '微笑', '眼神', '身影', '视线', '眼眶', '嘴唇', '眉头'];
  var SOUND = new Set('听闻响声鸣吼叫唤喝喊啼啸吟诵歌唱锣鼓钟磬');
  var ONOMATOPOEIA = new Set('哗啦呼嗡叮咚当锵轰隆淅沥沙潺涓啪');
  var SMELL_TASTE = new Set('香臭腥膻酸甜苦咸鲜甘烈醇');
  var TOUCH = new Set('冷暖寒热凉温滑涩软硬轻重厚薄干湿');
  var LIANGCI = new Set('个只条片道座所件把口声位名群队双对副张页封盏杯盘碗壶匹头尾枝叶根颗粒寸尺里步');
  var BIYU = ['好比', '仿佛', '好像', '恰似', '宛如', '犹如', '如同', '竟似', '浑如', '却似', '似', '如', '若'];
  var SHUOSHU = ['却说', '话说', '且说', '看官', '看倌', '且听', '下回分解', '有诗为证', '诗曰', '但见', '不在话下', '按下不表', '闲话休提', '未知', '毕竟'];
  var KAI_TOU = ['却说', '话说', '且说', '说话', '于是', '只见', '原来', '当日', '次日', '却见', '忽见', '且看', '看官', '正是', '当夜', '到了'];
  var RENSHEN_1 = ['我', '吾', '予', '余', '俺', '咱', '在下', '小生', '老朽', '贫道'];
  var RENSHEN_2 = ['你', '汝', '尔', '君', '公', '阁下', '足下', '贤弟'];
  var RENSHEN_3 = ['他', '她', '彼', '其', '此', '这', '那', '先生', '老君', '真人'];
  var HOUBAO = new Set('善美佳妙奇绝好英勇忠义孝慈贤明神圣清雅高洁忠良');
  var BIANBAO = new Set('恶丑劣蠢愚奸邪毒害贪淫凶残贱鄙俗伪诈狂妄');

  /* ===================== 文本工具 ===================== */
  function readBytes(path) {
    return new Promise(function (resolve, reject) {
      var fr = new FileReader();
      fr.onload = function () { resolve(fr.result); };
      fr.onerror = function () { reject(new Error('读取失败: ' + path)); };
      fr.readAsText(path, 'utf-8');
    });
  }
  function readText(path) {
    return new Promise(function (resolve, reject) {
      var fr = new FileReader();
      fr.onload = function () {
        var text = fr.result;
        // UTF-8 BOM 处理
        if (typeof text === 'string' && text.charCodeAt(0) === 0xfeff) text = text.slice(1);
        var dec;
        try { dec = new TextDecoder('utf-8').decode(text); } catch (e) { dec = null; }
        if (dec === null) {
          try { dec = new TextDecoder('gbk').decode(text); } catch (e) { dec = null; }
        }
        if (dec !== null) resolve(dec);
        else reject(new Error('无法解码: ' + path));
      };
      fr.onerror = function () { reject(new Error('读取失败: ' + path)); };
      fr.readAsText(path, 'utf-8');
    });
  }
  function hanChars(s) { return (s || '').replace(/[一-鿿]/g, function (c) { return c; }); }
  function splitSentences(text) {
    var parts = text.split(/[。！？!?…]+/);
    return parts.map(function (p) { return p.trim(); }).filter(function (p) { return hanChars(p); });
  }
  function splitParagraphs(text) {
    return text.split(/\n\s*\n/).map(function (p) { return p.trim(); }).filter(function (p) { return hanChars(p); });
  }
  function hanRuns(text) { return (text || '').match(/[一-鿿]+/g) || []; }
  function ngrams(text, n) {
    var c = {};
    var runs = hanRuns(text);
    for (var i = 0; i < runs.length; i++) {
      var run = runs[i];
      if (run.length < n) continue;
      for (var j = 0; j < run.length - n + 1; j++) c[run.slice(j, j + n)] = (c[run.slice(j, j + n)] || 0) + 1;
    }
    return c;
  }
  function countChars(text, chars) {
    var total = 0;
    var arr = chars instanceof Set ? Array.from(chars) : Array.isArray(chars) ? chars : (chars && chars.length ? chars : []);
    for (var i = 0; i < arr.length; i++) total += String(text).split(arr[i]).length - 1;
    return total;
  }
  function countTerms(text, terms) {
    var out = {};
    for (var i = 0; i < terms.length; i++) {
      var t = terms[i];
      var n = text.split(t).length - 1; // 等价 Python text.count(t)，支持多字词
      if (n > 0) out[t] = n;
    }
    return out;
  }
  // statistics 等价（对齐 Python 标准库：mean 算术均值 / median 中位数 / pstdev 总体标准差）
  var statistics = {
    mean: function (a) { a = a || []; return a.length ? a.reduce(function (s, x) { return s + x; }, 0) / a.length : 0; },
    median: function (a) {
      a = (a || []).slice().sort(function (x, y) { return x - y; });
      if (!a.length) return 0;
      var m = a.length >> 1;
      return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
    },
    pstdev: function (a) {
      a = a || [];
      if (a.length < 2) return 0;
      var m = a.reduce(function (s, x) { return s + x; }, 0) / a.length;
      var v = a.reduce(function (s, x) { return s + Math.pow(x - m, 2); }, 0) / a.length;
      return Math.sqrt(v);
    }
  };
  function sum(arr) { return Array.isArray(arr) ? arr.reduce(function (s, x) { return s + x; }, 0) : 0; }
  function pct(x, total) { return (total === 0 ? 0 : round2(100 * x / total)); }
  function perK(x, totalChars) { return (totalChars === 0 ? 0 : round2(1000 * x / totalChars)); }
  function round1(x) { return Math.round(x * 10) / 10; }
  function round2(x) { return Math.round(x * 100) / 100; }
  function cv(nums) {
    if (!nums.length || nums.length < 2) return 0;
    var m = nums.reduce(function (a, b) { return a + b; }, 0) / nums.length;
    if (!m) return 0;
    var sd = Math.sqrt(nums.reduce(function (a, b) { return a + Math.pow(b - m, 2); }, 0) / nums.length);
    return Math.round(sd / m, 3);
  }
  function judge(thresholds, value) {
    for (var i = 0; i < thresholds.length; i++) {
      if (value <= thresholds[i][0]) return thresholds[i][1];
    }
    return thresholds[thresholds.length - 1][1];
  }
  function dialogueRatio(text, totalHan) {
    var quoted = [];
    var re = /[「"“]([^」”"]+)[」”"]/g, m;
    while ((m = re.exec(String(text))) !== null) quoted.push(m[1]);
    var chars = quoted.reduce(function (a, b) { return a + hanChars(b).length; }, 0);
    return [pct(chars, totalHan), quoted.length];
  }

  /* ===================== collect：五维提取 ===================== */
  function collect(text, name) {
    var totalHan = hanChars(text).length;
    var sents = splitSentences(text);
    var paras = splitParagraphs(text);
    var sentLens = sents.map(function (s) { return hanChars(s).length; });
    var paraLens = paras.map(function (p) { return hanChars(p).length; });

    var d = { name: name, total_han: totalHan, sent_count: sents.length, para_count: paras.length };

    /* 句法 */
    var syn = {};
    if (sentLens.length) {
      syn['句长均值'] = round1(statistics.mean(sentLens));
      syn['句长中位'] = round1(statistics.median(sentLens));
      syn['句长标准差'] = round1(statistics.pstdev(sentLens));
      syn['最短句'] = Math.min.apply(null, sentLens);
      syn['最长句'] = Math.max.apply(null, sentLens);
    } else {
      syn['句长均值'] = syn['句长中位'] = syn['句长标准差'] = syn['最短句'] = syn['最长句'] = 0;
    }
    syn['短句率_10字内'] = pct(sentLens.filter(function (x) { return x <= 10; }).length, sentLens.length);
    syn['长句率_30字以上'] = pct(sentLens.filter(function (x) { return x >= 30; }).length, sentLens.length);
    syn['四字句数'] = sentLens.filter(function (x) { return x === 4; }).length;
    var punct = {};
    // 原 for...in 遍历的是字符串索引("0","1",...)而非字符，导致 punct['，'] 为 undefined → 密度全 NaN。
    // 改按字符 split 遍历，键才是真实标点。
    var PUNCT_SET = '，。！？；：、';
    for (var pi = 0; pi < PUNCT_SET.length; pi++) {
      var pc = PUNCT_SET.charAt(pi);
      punct[pc] = text.split('').filter(function (c) { return c === pc; }).length;
    }
    syn['标点统计'] = punct;
    syn['逗号每千字'] = perK(punct['，'], totalHan);
    syn['句号每千字'] = perK(punct['。'], totalHan);
    syn['疑问号每千字'] = perK(punct['？'], totalHan);
    syn['感叹号每千字'] = perK(punct['！'], totalHan);
    var kai = countTerms(text, KAI_TOU);
    syn['常见起笔'] = Object.keys(kai).map(function (k) { return [k, kai[k]]; }).sort(function (a, b) { return b[1] - a[1]; })
      .map(function (x) { return [x[0], x[1]]; }).slice(0, 8);
    // 字数对称句（疑似对偶）：仅处理含恰好一个逗号的一行，取前半/后半两段做长度对比
    var starts = KAI_TOU;
    var dui = [];
    var lineArr = String(text).split('\n');
    for (var i = 0; i < lineArr.length; i++) {
      var line = lineArr[i];
      if (line.split('，').length - 1 !== 1) continue;
      var parts2 = line.split('，');
      var a = parts2[0].trim(), b = parts2[1].trim();
      var la = hanChars(a).length, lb = hanChars(b).length;
      var startHit = false;
      for (var s = 0; s < KAI_TOU.length; s++) if (a.indexOf(KAI_TOU[s]) === 0) { startHit = true; break; }
      if (la === lb && la >= 4 && la <= 12 && !startHit) dui.push(line.trim());
    }
    syn['对偶样例'] = dui.slice(0, 5);
    syn['对偶句数'] = dui.length;
    d['句法'] = syn;

    /* 用词 */
    var dic = {};
    for (var n = 2; n <= 4; n++) {
      var top = ngrams(text, n);
      // ngrams 返回以 2/3/4 字 ngram 为键的普通对象，取频次最高的若干项
      var items = [];
      for (var k in top) {
        var c = top[k] || 0;
        if (c <= 0) continue;
        items.push([k, c]);
      }
      items.sort(function (a, b) { return b[1] - a[1]; });
      dic['高频' + n + '字词'] = items.slice(0, 18);
    }
    dic['文言虚词数'] = countChars(text, WENYAN_XUCI);
    dic['白话虚词数'] = countChars(text, BAIHUA_XUCI);
    var wen = dic['文言虚词数'], bai = dic['白话虚词数'];
    dic['文言度'] = pct(wen, wen + bai);
    var g2 = ngrams(text, 2);
    dic['双字多样性'] = pct(Object.keys(g2).length, sum(Object.values(g2)));
    dic['用字多样性'] = pct(Object.keys(new Set(hanChars(text).split(''))).length, totalHan);
    var aa = [], aabb = [];
    var reA = /([一-鿿])\1/g, reAB = /([一-鿿])\1([一-鿿])\2/g, m;
    while ((m = reA.exec(text)) !== null) aa.push(m[0]);
    while ((m = reAB.exec(text)) !== null) aabb.push(m[0]);
    dic['叠词AA数'] = aa.length;
    dic['叠词AABB数'] = aabb.length;
    dic['叠词样例'] = aabb.map(function (x) { return x; }).slice(0, 8);
    d['用词'] = dic;

    /* 节奏 */
    var rho = {};
    rho['句长变异系数'] = cv(sentLens);
    rho['段长变异系数'] = cv(paraLens);
    rho['段长均值'] = paraLens.length ? round1(statistics.mean(paraLens)) : 0;
    rho['段长中位'] = paraLens.length ? round1(statistics.median(paraLens)) : 0;
    var run = 0, maxRun = 0, bursts = 0;
    for (var x = 0; x < sentLens.length; x++) {
      if (sentLens[x] <= 10) { run++; maxRun = Math.max(maxRun, run); if (run === 3) bursts++; }
      else run = 0;
    }
    rho['最长连续短句'] = maxRun;
    rho['短句连发次数'] = bursts;
    var drr = dialogueRatio(text, totalHan);
    var dr = drr[0], qn = drr[1];
    rho['对话占比'] = dr;
    rho['对话段数'] = qn;
    var verse = [];
    for (var i2 = 0; i2 < text.split('\n').length; i2++) {
      var ln = text.split('\n')[i2];
      var llen = hanChars(ln).length;
      if (llen >= 4 && llen <= 8 && ln.split('，').length - 1 >= 1 && ln.trim().endsWith('。')) verse.push(ln.trim());
    }
    rho['韵文行数'] = verse.length;
    rho['韵文样例'] = verse.slice(0, 4);
    var chapters = (text.match(/^(第[0-9零一二三四五六七八九十百千]+回[^\n]*)(\n[\s\S]*?)\n?/gm) || [])
      .map(function (m) { return m; });
    // 每个 chapters[i] 就是"一整章"（标题+正文同在一个匹配里）。章末句 = 该章块最后一个非空句。
    // 旧写法误把整章块当成"标题/正文交替的 2N 元素"，按 c+=2 取 chapters[c+1]，章数奇数时越界成 undefined → 崩。
    var hooks = [];
    for (var ci = 0; ci < chapters.length; ci++) {
      var chBody = String(chapters[ci] || '');
      var chTitle = (chBody.match(/^第[0-9零一二三四五六七八九十百千]+回[^\n]*/m) || [''])[0];
      var chSent = splitSentences(chBody);
      if (chSent.length) hooks.push([chTitle.trim(), chSent.slice(-1)[0].trim().slice(0, 60)]);
    }
    rho['章节数'] = chapters.length;
    rho['章节末尾样例'] = hooks.slice(0, 6);
    var hookQ = hooks.filter(function (h) { return h[1].indexOf('？') !== -1 || ['未知', '且听', '毕竟', '正是'].some(function (k) { return h[1].indexOf(k) !== -1; }); }).length;
    rho['章末设钩比例'] = pct(hookQ, hooks.length);
    d['节奏'] = rho;

    /* 手感 */
    var tex = {};
    tex['颜色视觉词每千字'] = perK(countChars(text, SEEK_GAI) + countChars(text, VISUAL_WORDS), totalHan);
    tex['听觉词每千字'] = perK(countChars(text, SOUND), totalHan);
    tex['拟声词每千字'] = perK(countChars(text, ONOMATOPOEIA), totalHan);
    tex['嗅味词每千字'] = perK(countChars(text, SMELL_TASTE), totalHan);
    tex['触觉词每千字'] = perK(countChars(text, TOUCH), totalHan);
    tex['量词每千字'] = perK(countChars(text, LIANGCI), totalHan);
    tex['语气词每千字'] = perK(countChars(text, YUQI_CI), totalHan);
    tex['叠词每千字'] = perK(aa.length + aabb.length, totalHan);
    tex['第一人称'] = text.split('').filter(function (c) { return RENSHEN_1.indexOf(c) !== -1; }).length;
    tex['第二人称'] = text.split('').filter(function (c) { return RENSHEN_2.indexOf(c) !== -1; }).length;
    tex['第三人称'] = text.split('').filter(function (c) { return RENSHEN_3.indexOf(c) !== -1; }).length;
    d['手感'] = tex;

    /* 文风 */
    var sty = {};
    var sh = countTerms(text, SHUOSHU);
    sty['说书套语'] = Object.keys(sh).map(function (k) { return [k, sh[k]]; }).sort(function (a, b) { return b[1] - a[1]; });
    sty['说书套语每千字'] = perK(sum(Object.values(sh)), totalHan);
    var biyuHits = {};
    for (var bi = 0; bi < BIYU.length; bi++) { var bn = text.split(BIYU[bi]).length - 1; if (bn > 0) biyuHits[BIYU[bi]] = bn; }
    sty['比喻词'] = Object.keys(biyuHits).map(function (k) { return [k, biyuHits[k]]; }).sort(function (a, b) { return b[1] - a[1]; });
    sty['比喻每千字'] = perK(sum(Object.values(biyuHits)), totalHan);
    sty['褒义代理每千字'] = perK(countChars(text, HOUBAO), totalHan);
    sty['贬义代理每千字'] = perK(countChars(text, BIANBAO), totalHan);
    sty['文言度'] = dic['文言度'];
    sty['对话占比'] = dr;
    d['文风'] = sty;

    return d;
  }

  /* ===================== 渲染：Markdown -> HTML ===================== */
  function escHtml(s) {
    // 反引号是合法 HTML 字符，保留（报告用 `词` 标高频词）；旧版误替换成 <`> 导致乱码。
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }
  function inlineMd(md) {
    var out = escHtml(md);
    // 代码块
    out = out.replace(/```(\w*)\n?([\s\S]*?)```/g, function (m, lang, body) {
      return '<pre style="background:#f6f8fa;padding:12px;border-radius:6px;overflow:auto;font-size:12px">' +
        '<code>' + escHtml(body) + '</code></pre>';
    });
    // 表格：匹配"连续的 | 开头行"整块（一个表格可能多行），一次重建二维，
    // 不能逐行匹配（旧版非贪婪 [\s\S]*? 把每行各当成单行表格 → 16 个空 tbody）。
    // 正则全是非捕获组，replace 回调只有一个参数 m（整块表格），不能再用第二形参。
    out = out.replace(/(?:^[ \t]*\|.+\|\s*$\n?)+/gm, function (m) {
      var rawLines = m.replace(/\n$/, '').split('\n');
      var grid = rawLines.map(function (line) {
        return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(function (c) { return c.trim(); });
      }).filter(function (cells) { return cells.some(function (c) { return c.length; }); });
      // 去掉全 | 分隔行（每个单元格都是 ---/:--- 之类）
      var body = grid.filter(function (cells) {
        return !cells.every(function (c) { return /^:?-{1,}:?$/.test(c); });
      });
      if (body.length < 1) return m;
      var head = body[0];
      var rows2 = body.slice(1);
      var html = '<table><thead><tr>' +
        head.map(function (h) { return '<th>' + escHtml(h) + '</th>'; }).join('') + '</tr></thead>' +
        (rows2.length ? '<tbody>' + rows2.map(function (cells) { return '<tr>' + cells.map(function (c) { return '<td>' + escHtml(c) + '</td>'; }).join('') + '</tr>'; }).join('') + '</tbody>' : '') +
        '</table>';
      return html + '\n';
    });
    // 列表
    out = out.replace(/^(\s*)[-*]\s+(.*)$/gm, function (m, pre, item) {
      return '<ul>' + pre + '<li>' + item + '</li></ul>';
    });
    out = out.replace(/^(\s*)[-*]\s+\[[ xX]\](.*)$/gm, function (m, pre, item) {
      return '<li>' + item + '</li>';
    });
    // 加粗/斜体/行内标签
    out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    out = out.replace(/\*([^*]+)\*/g, '<em>$1</em>');
    out = out.replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
    return out;
  }
  function renderMarkdown(md) {
    return inlineMd(md);
  }
  function renderReport(d) {
    // 直接基于 render_md 逻辑生成报告文本（与 renderReportMD 一致）
    return renderReportMD(d);
  }
  function renderReportMD(d) {
    var syn = d['句法'], dic = d['用词'], rho = d['节奏'], tex = d['手感'], sty = d['文风'];
    var L = [];
    L.push('# 《' + d['name'] + '》文风体检报告');
    L.push('');
    L.push('> 样本：正文汉字 **' + d['total_han'] + '** 字，切出 **' + d['sent_count'] + '** 句、**' + d['para_count'] + '** 段。');
    L.push('> 指标是「经验代理量」，用来描述写法习惯，不是文学定论；阈值只是参考尺子。');
    L.push('');
    L.push('## 一、句法（句子怎么搭）');
    L.push('');
    L.push('| 指标 | 数值 |');
    L.push('| --- | --- |');
    L.push('| 平均句长 | ' + syn['句长均值'] + ' 字 |');
    L.push('| 句长中位数 / 标准差 | ' + syn['句长中位'] + ' / ' + syn['句长标准差'] + ' 字 |');
    L.push('| 最短 / 最长句 | ' + syn['最短句'] + ' / ' + syn['最长句'] + ' 字 |');
    L.push('| 短句率（≤10字） | ' + syn['短句率_10字内'] + '% |');
    L.push('| 长句率（≥30字） | ' + syn['长句率_30字以上'] + '% |');
    L.push('| 四字句 | ' + syn['四字句数'] + ' 句 |');
    L.push('| 字数对称句（疑似对偶） | 约 ' + syn['对偶句数'] + ' 句 |');
    L.push('| 逗号 / 句号密度 | 每千字 ' + syn['逗号每千字'] + ' / ' + syn['句号每千字'] + ' |');
    L.push('| 问号 / 叹号密度 | 每千字 ' + syn['疑问号每千字'] + ' / ' + syn['感叹号每千字'] + ' |');
    L.push('');
    L.push('**白话解读：** ' + judge([[12, '句子偏短，干脆利落，读起来快。'], [22, '句子中等，叙述平稳。'], [Infinity, '句子偏长，铺陈多，读起来慢、有描摹感。']], syn['句长均值'])) + '；常用起笔：' + (syn['常见起笔'] && syn['常见起笔'].length ? syn['常见起笔'].map(function (p) { return '`' + p[0] + '`×' + p[1]; }).join('、') + '。' : '无。');
    L.push('');
    if (syn['对偶样例']) {
      L.push('字数对称句样例（原文，疑似对偶）：');
      syn['对偶样例'].forEach(function (s) { L.push('> ' + s); });
      L.push('');
    }
    L.push('## 二、用词（挑什么字眼）');
    L.push('');
    L.push('- 文言度（文言虚词占比）：**' + dic['文言度'] + '%** —— ' + judge([[15, '基本白话。'], [35, '半文半白。'], [Infinity, '偏文言、书面气重。']], dic['文言度']) + '');
    L.push('- 双字用词多样性：' + dic['双字多样性'] + '% （越高用词越散，越低越爱重复固定搭配）');
    L.push('- 用字多样性：' + dic['用字多样性'] + '%');
    L.push('- 叠词：AA 式 ' + dic['叠词AA数'] + ' 处、AABB 式 ' + dic['叠词AABB数'] + ' 处');
    if (dic['叠词样例']) {
      L.push('  叠词样例：' + dic['叠词样例'].join('、'));
    }
    L.push('');
    for (var n = 2; n <= 4; n++) {
      var top = (dic['高频' + n + '字词'] || []).slice(0, 12);
      L.push('高频 ' + n + ' 字词：' + top.map(function (w) { return '`' + w[0] + '`(' + w[1] + ')'; }).join('、'));
      L.push('');
    }
    L.push('## 三、节奏（快慢怎么控）');
    L.push('');
    L.push('| 指标 | 数值 |');
    L.push('| --- | --- |');
    L.push('| 句长起伏（变异系数） | ' + rho['句长变异系数'] + ' |');
    L.push('| 段长起伏（变异系数） | ' + rho['段长变异系数'] + ' |');
    L.push('| 段长均值 / 中位 | ' + rho['段长均值'] + ' / ' + rho['段长中位'] + ' 字 |');
    L.push('| 最长连续短句 | ' + rho['最长连续短句'] + ' 句 |');
    L.push('| 短句连发（≥3句成串） | ' + rho['短句连发次数'] + ' 次 |');
    L.push('| 对话占比 | ' + rho['对话占比'] + '% （' + rho['对话段数'] + ' 段） |');
    L.push('| 韵文行数（诗/词代理） | ' + rho['韵文行数'] + ' 行 |');
    L.push('| 章节数 / 章末设钩比例 | ' + rho['章节数'] + ' 章 / ' + rho['章末设钩比例'] + '% |');
    L.push('');
    L.push('**白话解读：** 句长起伏 ' + judge([[0.35, '小，节奏平'], [0.6, '中等，有张弛'], [Infinity, '大，长短交错明显，读起来跌宕']], rho['句长变异系数']) + '；对话占 ' + rho['对话占比'] + '%' + (rho['对话占比'] < 10 ? '，偏叙述。' : '，偏场景化。') + '。');
    L.push('');
    if (rho['韵文样例']) {
      L.push('韵文样例：');
      rho['韵文样例'].forEach(function (s) { L.push('> ' + s); });
      L.push('');
    }
    if (rho['章节末尾样例']) {
      L.push('章末收尾样例（看它怎么留钩子）：');
      rho['章节末尾样例'].forEach(function (h) { L.push('> **' + h[0] + '** …' + h[1]); });
      L.push('');
    }
    L.push('## 四、手感（画面与体感）');
    L.push('');
    L.push('| 感官通道 | 每千字出现 |');
    L.push('| --- | --- |');
    L.push('| 视觉/颜色/状态 | ' + tex['颜色视觉词每千字'] + ' |');
    L.push('| 听觉 | ' + tex['听觉词每千字'] + ' |');
    L.push('| 拟声/摹声 | ' + tex['拟声词每千字'] + ' |');
    L.push('| 嗅觉/味觉 | ' + tex['嗅味词每千字'] + ' |');
    L.push('| 触觉 | ' + tex['触觉词每千字'] + ' |');
    L.push('| 量词（具象代理） | ' + tex['量词每千字'] + ' |');
    L.push('| 语气词 | ' + tex['语气词每千字'] + ' |');
    L.push('| 叠词 | ' + tex['叠词每千字'] + ' |');
    L.push('');
    L.push('人称使用：第一人称 ' + tex['第一人称'] + '、第二人称 ' + tex['第二人称'] + '、第三人称 ' + tex['第三人称'] + '（代理计数，有重叠）。');
    L.push('');
    L.push('## 五、文风（整体腔调）');
    L.push('');
    L.push('- 说书人腔：每千字 ' + sty['说书套语每千字'] + ' 处。命中：' + (sty['说书套语'] && sty['说书套语'].length ? sty['说书套语'].map(function (p) { return '`' + p[0] + '`×' + p[1]; }).join('、') : '无。'));
    L.push('- 比喻：每千字 ' + sty['比喻每千字'] + ' 处。常用：' + (sty['比喻词'] && sty['比喻词'].length ? sty['比喻词'].map(function (p) { return '`' + p[0] + '`×' + p[1]; }).join('、') : '无。'));
    L.push('- 褒义/贬义代理：每千字 ' + sty['褒义代理每千字'] + '/' + sty['贬义代理每千字'] + '。');
    L.push('- 综合：文言度 ' + sty['文言度'] + '%，对话 ' + sty['对话占比'] + '%' + (sty['说书套语每千字'] > 2 ? '，说书人口吻明显。' : '，不带说书人口吻。'));
    L.push('');
    L.push('## 六、仿写指令块（可直接注入 AI）');
    L.push('');
    L.push('```text');
    L.push('【目标文风画像 · 实测自《' + d['name'] + '》】');
    L.push('- 句法：平均句长 ' + syn['句长均值'] + ' 字，短句率 ' + syn['短句率_10字内'] + '%，长句率 ' + syn['长句率_30字以上'] + '%，句长起伏' + (rho['句长变异系数'] > 0.6 ? '大' : (rho['句长变异系数'] > 0.35 ? '中' : '小')) + '。');
    L.push('常用起笔：' + (syn['常见起笔'] && syn['常见起笔'].length ? syn['常见起笔'].map(function (p) { return p[0]; }).join('、') : '无。'));
    L.push('- 用词：' + (dic['文言度'] > 35 ? '偏文言' : (dic['文言度'] > 15 ? '半文半白' : '偏白话')) + '（文言度 ' + dic['文言度'] + '%），高频词：' + (dic['高频2字词'] ? dic['高频2字词'].slice(0, 10).map(function (w) { return '`' + w[0] + '`'; }).join('、') : '无') + '；叠词 ' + (dic['叠词AA数'] + dic['叠词AABB数']) + ' 处。');
    L.push('- 节奏：对话占 ' + rho['对话占比'] + '%，韵文穿插 ' + rho['韵文行数'] + ' 行，章末设钩 ' + rho['章末设钩比例'] + '%。');
    L.push('- 手感：视觉/听觉每千字 ' + tex['颜色视觉词每千字'] + '/' + tex['听觉词每千字'] + '，语气词 ' + tex['语气词每千字'] + '，量词 ' + tex['量词每千字'] + '。');
    L.push('- 文风：' + (sty['说书套语每千字'] > 2 ? '说书人腔（' + sty['说书套语'].map(function (k) { return k[0]; }).join('、') + '）' : '现代书面/白话') + '，比喻每千字 ' + sty['比喻每千字'] + ' 处。');
    L.push('要求：按上述句法、用词、节奏、手感、文风来写；保留「怎么写的规律」，更换人物、场景、情节与具体字句，不得照搬原文词句。');
    L.push('```');
    L.push('');
    L.push('---');
    L.push('*本报告由文风提取器生成，指标为经验代理量，供创作参考。*');
    return L.join('\n');
  }

  /* ===================== 画像 prompt 生成 ===================== */
  function buildPromptBlock(d) {
    var syn = d['句法'], dic = d['用词'], rho = d['节奏'], tex = d['手感'], sty = d['文风'];
    var parts = [
      '【目标文风画像 · 实测自《' + d['name'] + '》】',
      '- 句法：平均句长 ' + syn['句长均值'] + ' 字，短句率 ' + syn['短句率_10字内'] + '%，长句率 ' + syn['长句率_30字以上'] + '%，句长起伏' + (rho['句长变异系数'] > 0.6 ? '大' : (rho['句长变异系数'] > 0.35 ? '中' : '小')) + '。',
      '常用起笔：' + (syn['常见起笔'] && syn['常见起笔'].length ? syn['常见起笔'].map(function (p) { return p[0]; }).join('、') : '无。') + '。',
      '- 用词：' + (dic['文言度'] > 35 ? '偏文言' : (dic['文言度'] > 15 ? '半文半白' : '偏白话')) + '（文言度 ' + dic['文言度'] + '%），高频词：' + (dic['高频2字词'] ? dic['高频2字词'].slice(0, 10).map(function (w) { return '`' + w[0] + '`'; }).join('、') : '无') + '；叠词 ' + (dic['叠词AA数'] + dic['叠词AABB数']) + ' 处。',
      '- 节奏：对话占 ' + rho['对话占比'] + '%，韵文穿插 ' + rho['韵文行数'] + ' 行，章末设钩 ' + rho['章末设钩比例'] + '%。',
      '- 手感：视觉/听觉每千字 ' + tex['颜色视觉词每千字'] + '/' + tex['听觉词每千字'] + '，语气词 ' + tex['语气词每千字'] + '，量词 ' + tex['量词每千字'] + '。',
      '- 文风：' + (sty['说书套语每千字'] > 2 ? '说书人腔（' + sty['说书套语'].map(function (k) { return k[0]; }).join('、') + '）' : '现代书面/白话') + '，比喻每千字 ' + sty['比喻每千字'] + ' 处。'
    ];
    parts.push('要求：按上述句法、用词、节奏、手感、文风来写；保留「怎么写的规律」，更换人物、场景、情节与具体字句，不得照搬原文词句。');
    return parts.join('\n');
  }

  /* ===================== 主入口 ===================== */
  function extractText(text) {
    var data = collect(text, '测试样本');
    var report = renderReportMD(data);
    var prompt = buildPromptBlock(data);
    return { data: data, report: report, prompt: prompt };
  }
  function extractTextFile(filePath) {
    return new Promise(function (resolve, reject) {
      var text = readText(filePath).then(function (t) {
        var data = collect(t, '文件样本');
        var report = renderReportMD(data);
        var prompt = buildPromptBlock(data);
        resolve({ data: data, report: report, prompt: prompt });
      });
      text.then(function (t) { resolve({ data: collect(t, '文件样本'), report: renderReportMD(collect(t, '文件样本')), prompt: buildPromptBlock(collect(t, '文件样本')) }); },
        function (e) { reject(e); });
    });
  }
  function describe(text) {
    var data = collect(text, '描述样本');
    return { data: data, report: renderReportMD(data), prompt: buildPromptBlock(data) };
  }
  function escInline(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/`/g, '&lt;`&gt;');
  }

  var StyleExtractor = {
    collect: collect,
    extractText: extractText,
    extractTextFile: extractTextFile,
    describe: describe,
    renderReport: renderReportMD,
    renderPrompt: function (d) { return buildPromptBlock(d); },
    renderData: function (d) {
      var html = renderMarkdown(renderReportMD(d));
      return '<div class="extract-view">' + html + '</div>';
    },
    renderReportHTML: function (d) { return renderReportMD(d); },
    escInline: escInline,
    hanChars: hanChars
  };

  window.StyleExtractor = StyleExtractor;
  window.__StyleExtractor = StyleExtractor;
})();
