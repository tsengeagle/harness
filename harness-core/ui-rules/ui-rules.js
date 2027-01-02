'use strict';
// 頁面行為的規則：讀 <specs-ui>/<頁>/rules.yaml、檢查格式與出處、產生前端測試用的 TypeScript。
// 格式與用法見同目錄的 README.md。需要 js-yaml（3.x 或 4.x）。
const fs = require('fs');
const path = require('path');
const yaml = require('js-yaml');

class UiRulesError extends Error {}

const TOP_KEYS = ['spec_version', 'kind', 'page', 'component', 'sources', 'rules', 'examples'];
const SOURCE_KINDS = ['decision', 'rule', 'doc'];

/** 3.x 的 load 可以建立任意物件，要指定安全的 schema；4.x 的預設就是安全的。 */
const parseYaml = text => yaml.load(text, { schema: yaml.DEFAULT_SAFE_SCHEMA || yaml.DEFAULT_SCHEMA });

/** 出處的寫法：清單，每一項寫 decision、rule、doc 其中一種；doc 可以再加 section。 */
function checkSourceFormat(list, where, fail) {
  if (!Array.isArray(list)) fail(`${where}必須是清單`);
  for (const item of list) {
    const keys = item && typeof item === 'object' ? Object.keys(item) : [];
    const kinds = keys.filter(k => SOURCE_KINDS.includes(k));
    const known = keys.every(k => SOURCE_KINDS.includes(k) || (k === 'section' && 'doc' in item));
    if (kinds.length !== 1 || !known || !keys.every(k => typeof item[k] === 'string')) {
      fail(`${where}的每一項要寫 ${SOURCE_KINDS.join('、')} 其中一種（doc 可以加 section），實際是 ${JSON.stringify(item)}`);
    }
  }
}

/** 讀一份 rules.yaml 並檢查格式；不合格丟 UiRulesError。 */
function readRules(text, where) {
  const doc = parseYaml(text);
  const fail = message => { throw new UiRulesError(`${where}：${message}`); };
  if (!doc || typeof doc !== 'object' || Array.isArray(doc)) fail('最上層必須是對應表');
  for (const key of Object.keys(doc)) if (!TOP_KEYS.includes(key)) fail(`不認得的欄位 ${key}`);
  for (const key of TOP_KEYS) if (!(key in doc)) fail(`缺少欄位 ${key}`);
  if (doc.spec_version !== 1) fail('spec_version 必須是 1');
  if (doc.kind !== 'ui-rules') fail('kind 必須是 ui-rules');
  if (!Array.isArray(doc.rules) || doc.rules.length === 0) fail('rules 必須是非空的清單');
  checkSourceFormat(doc.sources, 'sources ', fail);
  const ids = new Set();
  for (const rule of doc.rules) {
    if (!rule || typeof rule.id !== 'string' || typeof rule.text !== 'string') fail('每條規則要有 id 與 text');
    for (const key of Object.keys(rule)) if (!['id', 'text', 'source'].includes(key)) fail(`規則 ${rule.id} 有不認得的欄位 ${key}`);
    if (ids.has(rule.id)) fail(`規則 ${rule.id} 重複`);
    ids.add(rule.id);
    if (!rule.source || rule.source.length === 0) fail(`規則 ${rule.id} 要有 source`);
    checkSourceFormat(rule.source, `規則 ${rule.id} 的 source `, fail);
  }
  const ex = doc.examples;
  if (!ex || !Array.isArray(ex.columns) || !Array.isArray(ex.rows) || ex.rows.length === 0) fail('examples 要有 columns 與非空的 rows');
  for (const key of Object.keys(ex)) if (!['columns', 'rows'].includes(key)) fail(`examples 有不認得的欄位 ${key}`);
  ex.rows.forEach((row, i) => {
    if (!Array.isArray(row) || row.length !== ex.columns.length) fail(`rows[${i}] 的長度與 columns 不同`);
  });
  return doc;
}

/** 測試要用的部分。出處只在這裡檢查，不放進產生的檔案。 */
function toTestData(doc) {
  const { columns, rows } = doc.examples;
  return {
    page: doc.page,
    component: doc.component,
    rules: doc.rules.map(r => ({ id: r.id, text: r.text })),
    rows: rows.map(row => Object.fromEntries(columns.map((c, j) => [c, row[j] === undefined ? null : row[j]])))
  };
}

/** <specs-ui> 底下每一頁的規則，依目錄名稱排序：[{ name, where, doc }]。 */
function readAll(specsUiDir) {
  if (!fs.existsSync(specsUiDir)) return [];
  const pages = [];
  for (const name of fs.readdirSync(specsUiDir).sort()) {
    const file = path.join(specsUiDir, name, 'rules.yaml');
    if (!fs.existsSync(file)) continue;
    const where = path.relative(process.cwd(), file);
    pages.push({ name, where, doc: readRules(fs.readFileSync(file, 'utf8'), where) });
  }
  return pages;
}

function collectIds(node, out) {
  if (Array.isArray(node)) node.forEach(n => collectIds(n, out));
  else if (node && typeof node === 'object') {
    if (typeof node.id === 'string') out.add(node.id);
    Object.values(node).forEach(n => collectIds(n, out));
  }
  return out;
}

/**
 * 核對出處要用的東西，從 repo 讀。
 *   decisions     裁決編號。紀錄的位置讀清冊的 @decision-log；只認最高層的標題，內文提到的不算
 *   backendRules  後端規格（model.yaml、usecases.yaml）的規則編號；這個 repo 沒有後端規格時是 null
 *   hasDoc        文件在不在
 */
function repoSources(root, { manifest, specs }) {
  const found = fs.readFileSync(path.join(root, manifest), 'utf8').match(/^@decision-log[ \t]+(\S+)/m);
  if (!found) throw new UiRulesError(`${manifest} 沒有 @decision-log`);
  const log = fs.readFileSync(path.join(root, found[1]), 'utf8');
  const headings = [...log.matchAll(/^(#+)[ \t]*(D-\d+)\b/gm)];
  const top = Math.min(...headings.map(m => m[1].length));
  const specsDir = path.join(root, specs);
  let backendRules = null;
  if (fs.existsSync(specsDir)) {
    backendRules = new Set();
    for (const dir of fs.readdirSync(specsDir)) {
      for (const name of ['model.yaml', 'usecases.yaml']) {
        const file = path.join(specsDir, dir, name);
        if (fs.existsSync(file)) collectIds(parseYaml(fs.readFileSync(file, 'utf8')), backendRules);
      }
    }
  }
  return {
    decisions: new Set(headings.filter(m => m[1].length === top).map(m => m[2])),
    backendRules,
    hasDoc: rel => fs.existsSync(path.join(root, rel)) && fs.statSync(path.join(root, rel)).isFile()
  };
}

/**
 * 出處指向的東西要存在，不存在就丟 UiRulesError。回傳沒有辦法核對的規則編號。
 * 沒有後端規格時，只核對前端自己的規則：字首（最後一個 - 之前）是前端用過的。其他的當成後端的規則。
 */
function checkSourcesExist(pages, known) {
  const own = new Set(pages.flatMap(p => p.doc.rules.map(r => r.id)));
  const prefix = id => id.slice(0, id.lastIndexOf('-'));
  const ownPrefixes = new Set([...own].map(prefix));
  const problems = [];
  const unchecked = [];
  for (const { doc, where } of pages) {
    const lists = [['sources', doc.sources], ...doc.rules.map(r => [`規則 ${r.id}`, r.source])];
    for (const [place, list] of lists) {
      for (const { decision, rule, doc: file } of list) {
        if (decision && !known.decisions.has(decision)) problems.push(`${where}：${place} 指向不存在的裁決 ${decision}`);
        if (file && !known.hasDoc(file)) problems.push(`${where}：${place} 指向不存在的文件 ${file}`);
        if (!rule || own.has(rule)) continue;
        if (known.backendRules ? !known.backendRules.has(rule) : ownPrefixes.has(prefix(rule))) {
          problems.push(`${where}：${place} 指向不存在的規則 ${rule}`);
        } else if (!known.backendRules) {
          unchecked.push(rule);
        }
      }
    }
  }
  if (problems.length) throw new UiRulesError(problems.join('\n'));
  return unchecked;
}

/** 產生的 TypeScript；沒有任何一頁時是 null。 */
function generate(pages, specsUi) {
  if (pages.length === 0) return null;
  const all = Object.fromEntries(pages.map(p => [p.name, toTestData(p.doc)]));
  return `// 由 harness-core/ui-rules/generate.js 從 ${specsUi}/ 產生。不要手改；改規則請改 ${specsUi}/ 再重新產生。\n`
    + '/* eslint-disable */\n'
    + `export const UI_RULES = ${JSON.stringify(all, null, 2)} as const;\n`;
}

module.exports = { UiRulesError, readRules, readAll, repoSources, checkSourcesExist, generate };
