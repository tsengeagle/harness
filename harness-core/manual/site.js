'use strict';
// 說明書的網站：手冊 manual/<功能>.md → <功能>.html；
// 說明書 handbook/<名稱>.md → handbook-<名稱>.html，handbook/index.md → 入口 index.html。
// 產生的網頁由專案在打包時帶進網站，看的人不需要原始碼平台的權限。
// 只支援手冊用到的 Markdown；遇到不支援的寫法直接失敗，不要悄悄產生錯的網頁。只用 Node 內建的模組。

const ITEM = /^(\s*)([-*]|\d+\.)\s+(.*)$/;

const STYLE = `
:root { color-scheme: light; }
body { margin: 0; color: #212529; background: #fff; font: 16px/1.75 "Microsoft JhengHei", "PingFang TC", "Noto Sans TC", sans-serif; }
nav { background: #29546d; padding: .6rem 1.5rem; }
nav a { color: #fff; margin-right: 1.5rem; }
main { max-width: 60rem; margin: 0 auto; padding: 1rem 1.5rem 4rem; }
h1 { font-size: 1.7rem; line-height: 1.4; }
h2 { font-size: 1.35rem; margin-top: 2.5rem; padding-bottom: .3rem; border-bottom: 1px solid #ced4da; }
h3 { font-size: 1.1rem; margin-top: 1.8rem; }
a { color: #0b5394; }
img { display: block; max-width: 100%; height: auto; margin: 1rem 0; border: 1px solid #ced4da; }
.table { overflow-x: auto; }
table { border-collapse: collapse; margin: 1rem 0; }
th, td { border: 1px solid #ced4da; padding: .4rem .7rem; text-align: left; vertical-align: top; }
th { background: #eef2f5; }
code { background: #f1f3f5; padding: .1rem .3rem; border-radius: 3px; font-size: .9em; overflow-wrap: anywhere; }
pre { background: #f1f3f5; padding: .8rem 1rem; border-radius: 3px; overflow-x: auto; }
pre code { padding: 0; background: none; overflow-wrap: normal; }
.flow { margin: 1rem 0; }
.flow p { display: flex; flex-wrap: wrap; align-items: center; gap: .3rem .5rem; margin: .5rem 0; }
.flow b { padding: .2rem .7rem; border: 1px solid #29546d; border-radius: 4px; background: #eef4f7; font-weight: normal; }
.flow i { color: #495057; font-style: normal; font-size: .9em; }
blockquote { margin: 1rem 0; padding: .2rem 1rem; border-left: 4px solid #29546d; background: #f6f8fa; }
`;

function escape(text) {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/** 只放行網址與相對路徑，不接受 javascript: 之類的連結。 */
function safeUrl(url) {
  if (/^[a-z][a-z0-9+.-]*:/i.test(url) && !/^https?:/i.test(url)) throw new Error(`不支援的連結：${url}`);
  return escape(url);
}

/** 行內：程式碼、圖、連結、粗體。提到其他手冊（`manual/<功能>.md`）時連到它的網頁。 */
function inline(text, names) {
  const kept = [];
  const keep = (html) => `\u0000${kept.push(html) - 1}\u0000`;
  const marked = text
    .replace(/`([^`]+)`/g, (whole, code) => {
      const other = /^(?:docs\/)?manual\/([a-z0-9-]+)\.md$/.exec(code);
      return keep(other && names.includes(other[1])
        ? `<a href="${other[1]}.html"><code>${escape(code)}</code></a>` : `<code>${escape(code)}</code>`);
    })
    .replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (whole, alt, src) => keep(`<img src="${safeUrl(src)}" alt="${escape(alt)}">`))
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (whole, label, href) => keep(`<a href="${safeUrl(href)}">${escape(label)}</a>`));
  let html = escape(marked).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  while (/\u0000\d+\u0000/.test(html)) html = html.replace(/\u0000(\d+)\u0000/g, (whole, index) => kept[Number(index)]);
  return html;
}

/** 流程圖：一行一段，「甲 → 乙 →|條件| 丙」。 */
function flow(lines) {
  const rows = lines.filter((line) => line.trim()).map((line) => {
    const parts = line.trim().split(/\s*→(?:\|([^|]+)\|)?\s*/);
    if (parts.length < 3 || parts.some((part, i) => i % 2 === 0 && !part)) throw new Error(`流程圖的寫法不對：${line}`);
    return `<p>${parts.map((part, i) => (i % 2 ? `<i>${part ? `${escape(part)} ` : ''}→</i>` : `<b>${escape(part)}</b>`)).join('')}</p>`;
  });
  return `<div class="flow">\n${rows.join('\n')}\n</div>`;
}

function cells(line) {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split(/(?<!\\)\|/).map((cell) => cell.trim().replace(/\\\|/g, '|'));
}

const indentOf = (line) => /^\s*/.exec(line)[0].length;

function blocks(lines, names) {
  const out = [];
  let at = 0;
  while (at < lines.length) {
    const line = lines[at];
    if (!line.trim()) { at += 1; continue; }
    const fence = /^```(\w*)$/.exec(line);
    if (fence) {
      const end = lines.indexOf('```', at + 1);
      if (end < 0) throw new Error(`程式碼區塊沒有結尾：${line}`);
      const code = lines.slice(at + 1, end);
      if (fence[1] === 'mermaid') throw new Error('不支援 mermaid，流程圖用 flow 區塊');
      out.push(fence[1] === 'flow' ? flow(code) : `<pre><code>${escape(code.join('\n'))}</code></pre>`);
      at = end + 1;
      continue;
    }
    if (/^\s*(```|~~~)/.test(line) || /^\s*<(?!!--)/.test(line)) throw new Error(`不支援的寫法：${line}`);
    if (/^<!--.*-->$/.test(line.trim())) { at += 1; continue; }
    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    if (heading) {
      out.push(`<h${heading[1].length}>${inline(heading[2], names)}</h${heading[1].length}>`);
      at += 1;
      continue;
    }
    if (/^>/.test(line)) {
      const quoted = [];
      while (at < lines.length && /^>/.test(lines[at])) quoted.push(lines[at++].replace(/^>\s?/, ''));
      out.push(`<blockquote>\n${blocks(quoted, names)}\n</blockquote>`);
      continue;
    }
    if (/^\s*\|/.test(line)) {
      const rows = [];
      while (at < lines.length && /^\s*\|/.test(lines[at])) rows.push(lines[at++]);
      if (rows.length < 2 || !/^[\s|:-]+$/.test(rows[1])) throw new Error(`表格沒有分隔列：${line}`);
      const width = cells(rows[0]).length;
      const row = (text, tag) => {
        const values = cells(text);
        if (values.length !== width) throw new Error(`表格的欄數不同：${text}`);
        return `<tr>${values.map((value) => `<${tag}>${inline(value, names)}</${tag}>`).join('')}</tr>`;
      };
      out.push(`<div class="table"><table>\n<thead>${row(rows[0], 'th')}</thead>\n<tbody>\n`
        + `${rows.slice(2).map((text) => row(text, 'td')).join('\n')}\n</tbody>\n</table></div>`);
      continue;
    }
    if (ITEM.test(line)) {
      const [, , marker] = ITEM.exec(line);
      const base = indentOf(line);
      const ordered = /\d/.test(marker);
      const items = [];
      while (at < lines.length) {
        const item = ITEM.exec(lines[at]);
        if (item && indentOf(lines[at]) === base && /\d/.test(item[2]) === ordered) {
          items.push([item[3]]);
          at += 1;
        } else if (!lines[at].trim()) {
          // 空行之後仍然縮排，或是同一層的下一項，才算同一個清單
          let next = at;
          while (next < lines.length && !lines[next].trim()) next += 1;
          const following = next < lines.length ? ITEM.exec(lines[next]) : null;
          const same = following && indentOf(lines[next]) === base && /\d/.test(following[2]) === ordered;
          if (next === lines.length || (indentOf(lines[next]) <= base && !same)) break;
          items[items.length - 1].push('');
          at = next;
        } else if (indentOf(lines[at]) > base) {
          items[items.length - 1].push(lines[at++]);
        } else {
          break;
        }
      }
      const tag = ordered ? 'ol' : 'ul';
      const start = ordered && parseInt(marker, 10) !== 1 ? ` start="${parseInt(marker, 10)}"` : '';
      const body = items.map(([first, ...rest]) => {
        const indent = Math.min(...rest.filter((text) => text.trim()).map(indentOf), Infinity);
        const inner = rest.map((text) => text.slice(Number.isFinite(indent) ? indent : 0));
        // 第一行後面直接接的文字是同一段；清單、表格、圖與空行之後的是下一塊
        let same = 0;
        while (same < inner.length && inner[same].trim() && !ITEM.test(inner[same]) && !/^\s*(\||>|!\[)/.test(inner[same])) same += 1;
        const text = [first, ...inner.slice(0, same)].map((part) => inline(part.trim(), names)).join('<br>\n');
        const more = blocks(inner.slice(same), names);
        return `<li>${text}${more ? `\n${more}\n` : ''}</li>`;
      });
      out.push(`<${tag}${start}>\n${body.join('\n')}\n</${tag}>`);
      continue;
    }
    const paragraph = [];
    while (at < lines.length && lines[at].trim() && !/^(#{1,4}\s|>|\s*\||<!--|```)/.test(lines[at]) && !ITEM.test(lines[at])) {
      paragraph.push(inline(lines[at++].trim(), names));
    }
    out.push(`<p>${paragraph.join('\n')}</p>`);
  }
  return out.join('\n');
}

/** 手冊的名稱：第一個標題，去掉「（操作手冊，D-…）」；沒有標題時用檔名。 */
function titleOf(markdown, name) {
  const heading = /^#\s+(.*)$/m.exec(markdown);
  return (heading ? heading[1] : name).replace(/（操作手冊[^）]*）/, '').trim();
}

const DEFAULTS = { siteName: '說明書', homeLabel: '', homeUrl: '/' };

/** related 是和這份手冊有關的說明書：[{ name, title }]。config 是專案的設定（manual.js 的 readConfig）。 */
function document(title, body, related = [], config = DEFAULTS) {
  const home = config.homeLabel ? `<a href="${escape(config.homeUrl)}">${escape(config.homeLabel)}</a>` : '';
  const links = related.map((book) => `<a href="handbook-${book.name}.html">${escape(book.title)}</a>`).join('');
  return '<!DOCTYPE html>\n<!-- 由 harness-core/manual 產生，不要手改。 -->\n<html lang="zh-Hant-TW">\n<head>\n<meta charset="utf-8">\n'
    + '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
    + `<title>${escape(title)}${title === config.siteName ? '' : ` - ${escape(config.siteName)}`}</title>\n<style>${STYLE}</style>\n</head>\n<body>\n`
    + `<nav><a href="index.html">所有說明</a>${links}${home}</nav>\n`
    + `<main>\n${body}\n</main>\n</body>\n</html>\n`;
}

/** 一份手冊的網頁。 */
function page(markdown, names, name = '', related = [], config = DEFAULTS) {
  return document(titleOf(markdown, name), blocks(markdown.split('\n'), names), related, config);
}

// ── 說明書 ───────────────────────────────────────────────────────────

const REFERENCE = /^\[([^\]]+)\]:\s+(\S+)\s*$/gm;

/** 把 [文字][代號] 換成一般的連結，拿掉代號的定義。 */
function resolveReferences(markdown) {
  const urls = Object.fromEntries(Array.from(markdown.matchAll(REFERENCE), (m) => [m[1], m[2]]));
  return markdown.replace(REFERENCE, '').replace(/\[([^\]]+)\]\[([^\]]+)\]/g, (whole, label, key) => {
    if (!urls[key]) throw new Error(`沒有定義的連結：${whole}`);
    return `[${label}](${urls[key]})`;
  });
}

/** 標題的錨點，和 GitLab 的規則相同：「6. 接入與設定」→「6-接入與設定」。 */
function anchorOf(heading) {
  return heading.toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, '').trim().replace(/\s+/g, '-');
}

function anchorsOf(markdown) {
  return Array.from(markdown.matchAll(/^#{2,3}\s+(.*)$/gm), (m) => anchorOf(m[1]));
}

/** 說明書裡的連結：[{ label, href, kind, name, anchor }]。kind 是 manual、handbook 或 null（外部或不認得）。 */
function linksOf(markdown) {
  return Array.from(resolveReferences(markdown).matchAll(/\[([^\]]+)\]\(([^)\s]+)\)/g), ([, label, href]) => {
    const found = /^(\.\.\/manual\/)?([a-z0-9-]+)\.md(?:#(.+))?$/.exec(href);
    return { label, href, kind: found ? (found[1] ? 'manual' : 'handbook') : null, name: found && found[2], anchor: found && found[3] };
  });
}

function urlOf({ href, kind, name, anchor }) {
  if (!kind) return href;
  const file = kind === 'manual' ? name : name === 'index' ? 'index' : `handbook-${name}`;
  return `${file}.html${anchor ? `#${anchor}` : ''}`;
}

/** 一本說明書，或入口（index.md）的網頁。 */
function handbook(markdown, name, config = DEFAULTS) {
  const links = linksOf(markdown);
  let at = 0;
  const text = resolveReferences(markdown).replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (whole, label) => `[${label}](${urlOf(links[at++])})`);
  const body = blocks(text.split('\n'), []).replace(/<h([23])>(.*?)<\/h\1>/g,
    (whole, level, html) => `<h${level} id="${escape(anchorOf(html.replace(/<[^>]+>/g, '')))}">${html}</h${level}>`);
  return document(titleOf(markdown, name), body, [], config);
}

module.exports = { page, handbook, titleOf, linksOf, anchorsOf };
