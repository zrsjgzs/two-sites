const fs = require('fs');
let code = fs.readFileSync(__dirname + '/../style_extract.js', 'utf8').replace(/^#!.*\n/, '');
const window = {};
new Function('window', 'module', 'exports', code)(window, module, {});

// 1) 东游记全量
const dz = fs.readFileSync('E:/.workbuddy/吉祥/东游记原文/东游记.txt', 'utf8');
const r = window.StyleExtractor.extractText(dz);
console.log('东游记: 无NaN=' + (r.report.indexOf('NaN') < 0) + ' | 章节数=' + r.data['节奏']['章节数']);

// 2) 表格渲染验证（最小文本）
const r2 = window.StyleExtractor.extractText('却说短文本测试，句子短。'.repeat(10));
const html = window.StyleExtractor.renderData(r2.data);
const tbl = (html.match(/<table>/g) || []).length;
const td = (html.match(/<td>/g) || []).length;
console.log('表格: <table>数=' + tbl + ' | <td>数=' + td + ' (>0 数据行入表格)');
console.log('反引号乱码<`>存在?=' + (html.indexOf('<`>') >= 0));
console.log('白话解读正常(句长判词)?=' + (r.report.indexOf('句子偏长') >= 0 || r.report.indexOf('句子中等') >= 0 || r.report.indexOf('句子偏短') >= 0));

// 3) 东游记渲染不崩 + 无残留未处理表格竖线
const htmlDz = window.StyleExtractor.renderData(r.data);
console.log('东游记渲染: 无NaN=' + (htmlDz.indexOf('NaN') < 0) + ' | <table>数=' + (htmlDz.match(/<table>/g) || []).length + ' | <td>数=' + (htmlDz.match(/<td>/g) || []).length);
