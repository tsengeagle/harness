'use strict';
// 操作手冊（manual/）：檢查手冊、示意圖、e2e 截圖對得上，產生網頁。用法與設定見同目錄的 README.md。
// 網頁在前端打包之前產生到 docs/manual/，不提交；docs/manual/<功能>/ 的真實截圖照樣提交。
// 手冊的圖有兩種：示意圖 <功能>/mock/<編號>.png（畫面還沒建構），
// 與真實截圖 ../docs/manual/<功能>/<編號>.png（畫面已經存在、這次修法不改它）。
// 說明書（handbook/）和手冊做成同一個網站；格式與連結由這裡檢查。
// 只用 Node 內建的模組，CI 不需要安裝任何東西；產生示意圖的部分在 render.js（要瀏覽器）。
const fs = require('fs');
const path = require('path');
const site = require('./site');

const ID = /^[a-z0-9][a-z0-9-]*$/;
const IMAGE_REF = /!\[([^\]]*)\]\(([^)\s]+)\)/g;
const MOCK_DECISION = /<meta\s+name="mock-decision"\s+content="(D-\d{3,})"\s*\/?>/;
const MOCK_EXTRA = /\.css$/;   // 示意圖自己的樣式可以放在 mock/ 底下
// 圖是不是真實截圖、功能上線了沒，由工具判斷，手冊自己寫就會過時
const SELF_STATUS = /真實截圖|示意圖/;
const NOT_ONLINE = '> 這個功能還沒有上線，圖是示意圖。';

/** 讀文字檔，換行一律當成 LF：Windows 的 core.autocrlf 簽出是 CRLF，CI 是 LF，比對不能因此不同。 */
function readText(file) {
  return fs.readFileSync(file, 'utf8').replace(/\r\n/g, '\n');
}

/** 說明書的章節，編號、名稱與順序都固定。專案可以在設定換成自己的；空的清單是不檢查。 */
const DEFAULT_CHAPTERS = ['用途', '誰可以做什麼', '名詞', '運作方式', '操作', '接入與設定', '維運', '常見問題', '已知限制', '依據'];
const CONFIG_KEYS = ['site_name', 'home_label', 'home_url', 'chapters', 'mock_styles', 'screenshot_style', 'playwright_config'];
const LIST_KEYS = ['chapters', 'mock_styles'];

/** 專案的設定 manual/config.json；沒有這個檔案時全部用預設。打錯的欄位直接失敗，不要悄悄用預設。 */
function readConfig(root) {
  const file = path.join(root, 'manual', 'config.json');
  const given = fs.existsSync(file) ? JSON.parse(readText(file)) : {};
  for (const [key, value] of Object.entries(given)) {
    if (!CONFIG_KEYS.includes(key)) throw new Error(`manual/config.json：不認得的欄位 ${key}`);
    const list = Array.isArray(value) && value.every((item) => typeof item === 'string');
    if (LIST_KEYS.includes(key) ? !list : typeof value !== 'string') {
      throw new Error(`manual/config.json：${key} 要是${LIST_KEYS.includes(key) ? '文字的清單' : '文字'}`);
    }
  }
  return {
    siteName: given.site_name || '說明書',
    homeLabel: given.home_label || '',
    homeUrl: given.home_url || '/',
    chapters: (given.chapters || DEFAULT_CHAPTERS).map((title, i) => `${i + 1}. ${title}`),
    mockStyles: given.mock_styles || null,
    screenshotStyle: given.screenshot_style || '',
    playwrightConfig: given.playwright_config || 'playwright.manual.config.ts',
  };
}

/** toolDir 是這個工具在專案裡的位置；測試用暫存的目錄時才需要另外給。 */
function layout(root, toolDir = __dirname) {
  return {
    root,
    config: readConfig(root),
    // e2e 手冊腳本要從這裡 import shot()：從 e2e/ 到這個目錄的相對路徑
    e2eImport: `${path.relative(path.join(root, 'e2e'), toolDir).split(path.sep).join('/')}/e2e`,
    manualDir: path.join(root, 'manual'),
    handbookDir: path.join(root, 'handbook'),
    e2eDir: path.join(root, 'e2e'),
    publishDir: path.join(root, 'docs', 'manual'),
  };
}

function markdownIn(dir) {
  if (!fs.existsSync(dir)) return [];
  return fs.readdirSync(dir)
    .filter((name) => name.endsWith('.md') && name !== 'README.md')
    .map((name) => name.slice(0, -3))
    .sort();
}

/** manual/ 底下的手冊（README.md 以外的 .md），依名稱排序。 */
function features(paths) {
  return markdownIn(paths.manualDir);
}

/** handbook/ 底下的說明書：[{ name, markdown }]，包含入口 index。 */
function handbooks(paths) {
  return markdownIn(paths.handbookDir).map((name) => ({ name, markdown: readText(path.join(paths.handbookDir, `${name}.md`)) }));
}

/** 手冊引用的圖：[{ alt, ref, id, kind }]。kind 是 mock（示意圖）或 real（真實截圖）；都不是時 id 與 kind 是 null。 */
function imageRefs(feature, text) {
  const name = feature.replace(/[-]/g, '\\-');
  const kinds = [
    ['mock', new RegExp(`^${name}/mock/([^/]+)\\.png$`)],
    ['real', new RegExp(`^\\.\\./docs/manual/${name}/([^/]+)\\.png$`)],
  ];
  const refs = [];
  for (const match of text.matchAll(IMAGE_REF)) {
    let id = null;
    let kind = null;
    for (const [candidate, pattern] of kinds) {
      const found = pattern.exec(match[2]);
      if (found && ID.test(found[1])) [id, kind] = [found[1], candidate];
    }
    refs.push({ alt: match[1], ref: match[2], id, kind });
  }
  return refs;
}

/** e2e 手冊腳本裡 shot(page, '<編號>' 的編號。 */
function shotIds(text) {
  return new Set(Array.from(text.matchAll(/\bshot\(\s*\w+\s*,\s*['"`]([^'"`]+)['"`]/g), (m) => m[1]));
}

function e2eScript(paths, feature) {
  return path.join(paths.e2eDir, `${feature}-manual.spec.ts`);
}

function realShot(paths, feature, id) {
  return path.join(paths.publishDir, feature, `${id}.png`);
}

/** 在標題下面加一段；沒有標題時放在最前面。 */
function underTitle(markdown, line) {
  const title = /^#\s.*\n/.exec(markdown);
  return title ? `${title[0]}\n${line}\n${markdown.slice(title[0].length)}` : `${line}\n\n${markdown}`;
}

/** 給網頁用的手冊：有真實截圖的用真實截圖。缺任何一張（missing）時，沒有的用示意圖，並在最上面說明還沒有上線。 */
function publish(paths, feature) {
  const missing = [];
  const body = readText(path.join(paths.manualDir, `${feature}.md`)).replace(IMAGE_REF, (whole, alt) => {
    const [found] = imageRefs(feature, whole);
    if (!found.id) return whole;
    if (fs.existsSync(realShot(paths, feature, found.id))) return `![${alt}](${feature}/${found.id}.png)`;
    missing.push(found.id);
    return `![${alt}（示意圖）](../../manual/${feature}/mock/${found.id}.png)`;
  });
  return { missing, markdown: missing.length ? underTitle(body, NOT_ONLINE) : body };
}

/** 示意圖直接放進網頁裡，建構時不用另外清掉檔案。 */
function embedMocks(paths, html) {
  return html.replace(/src="\.\.\/\.\.\/(manual\/[^"]+\.png)"/g,
    (whole, file) => `src="data:image/png;base64,${fs.readFileSync(path.join(paths.root, file)).toString('base64')}"`);
}

/** 要產生的網頁：檔名 → 內容。每份手冊一頁，每本說明書一頁，加上入口。 */
function published(paths) {
  const names = features(paths);
  const manuals = names.map((name) => ({ name, ...publish(paths, name) }));
  const books = handbooks(paths);
  const mentions = (book, name) => site.linksOf(book.markdown).some((link) => link.kind === 'manual' && link.name === name);
  const files = {};
  for (const { name, markdown } of manuals) {
    const related = books.filter((book) => book.name !== 'index' && mentions(book, name))
      .map((book) => ({ name: book.name, title: site.titleOf(book.markdown, book.name) }));
    files[`${name}.html`] = embedMocks(paths, site.page(markdown, names, name, related, paths.config));
  }
  for (const book of books) {
    // 說明書用同一個判斷：連到的手冊有哪幾份還沒有上線
    const waiting = manuals.filter(({ name, missing }) => missing.length && mentions(book, name))
      .map(({ name, markdown }) => site.titleOf(markdown, name));
    const markdown = waiting.length ? underTitle(book.markdown, `> 還沒有上線的功能：${waiting.join('、')}。`) : book.markdown;
    files[book.name === 'index' ? 'index.html' : `handbook-${book.name}.html`] = site.handbook(markdown, book.name, paths.config);
  }
  return files;
}

/** 產生網頁到 docs/manual/，並清掉以前產生、現在沒有對應的；回傳有變動的檔名。 */
function writePublished(paths) {
  const files = published(paths);
  fs.mkdirSync(paths.publishDir, { recursive: true });
  const changed = fs.readdirSync(paths.publishDir).filter((name) => /\.(html|md)$/.test(name) && !(name in files));
  for (const name of changed) fs.unlinkSync(path.join(paths.publishDir, name));
  for (const [name, text] of Object.entries(files)) {
    const file = path.join(paths.publishDir, name);
    if (fs.existsSync(file) && readText(file) === text) continue;
    fs.writeFileSync(file, text);
    changed.push(name);
  }
  return changed;
}

/**
 * 還沒有建構、所以還沒有真實截圖的圖：manual/known-failures.txt，一行一個「<裁決>  docs/manual/<功能>/<編號>.png」。
 * 只有「有 e2e 手冊腳本、還沒有截圖」要登記；截圖有了、登記還在也是問題。
 */
function knownMissing(paths) {
  const file = path.join(paths.manualDir, 'known-failures.txt');
  // 一筆裁決一個檔案：manual/known-failures.d/D-<編號>.txt，寫法和舊檔相同（0.26.0）
  const folder = path.join(paths.manualDir, 'known-failures.d');
  const parts = fs.existsSync(folder)
    ? fs.readdirSync(folder).filter((name) => /^D-\d+\.txt$/.test(name)).sort().map((name) => [path.join(folder, name), `manual/known-failures.d/${name}`])
    : [];
  const files = (fs.existsSync(file) ? [[file, 'manual/known-failures.txt']] : []).concat(parts);
  return files.flatMap(([full, shown]) => readText(full).split('\n').map((line) => line.trim()).filter((line) => line && !line.startsWith('#')).map((line) => {
    const found = /^D-\d{3,}\s+(\S+)$/.exec(line);
    if (!found) throw new Error(`${shown}：要寫成「D-<編號>  docs/manual/<功能>/<編號>.png」：${line}`);
    return found[1];
  }));
}

/** 說明書的檢查：入口列出全部、章節齊全、連結存在、沒有主機位址（網站不用登入）。 */
function checkHandbooks(paths, names) {
  const problems = [];
  const books = handbooks(paths);
  const index = books.find((book) => book.name === 'index');
  if (!index) return names.length || books.length ? ['handbook/index.md：缺少說明書的入口'] : [];
  const listed = site.linksOf(index.markdown);
  for (const name of names) {
    if (!listed.some((link) => link.kind === 'manual' && link.name === name)) problems.push(`handbook/index.md：沒有列出操作手冊 manual/${name}.md`);
  }
  for (const { name, markdown } of books) {
    const where = `handbook/${name}.md`;
    if (!ID.test(name)) problems.push(`${where}：檔名只能用小寫英文、數字與 -`);
    if (name !== 'index') {
      if (!listed.some((link) => link.kind === 'handbook' && link.name === name)) problems.push(`handbook/index.md：沒有列出說明書 ${where}`);
      const chapters = Array.from(markdown.matchAll(/^## (.*)$/gm), (m) => m[1].trim());
      const wanted = paths.config.chapters;
      if (wanted.length && chapters.join('|') !== wanted.join('|')) problems.push(`${where}：章節要依序是 ${wanted.join('、')}`);
    }
    for (const found of markdown.matchAll(/\b\d{1,3}(?:\.\d{1,3}){3}\b/g)) problems.push(`${where}：不可以寫主機位址 ${found[0]}（網站不用登入就看得到）`);
    for (const link of site.linksOf(markdown)) {
      if (/^https?:/.test(link.href)) continue;
      const target = link.kind === 'manual' ? names.includes(link.name) : books.find((book) => link.kind && book.name === link.name);
      if (!target) problems.push(`${where}：連結不存在 ${link.href}`);
      else if (link.anchor && !(link.kind === 'handbook' && site.anchorsOf(target.markdown).includes(link.anchor))) problems.push(`${where}：章節不存在 ${link.href}`);
    }
  }
  return problems;
}

/** 產生的網頁裡，連到網站內其他頁的連結都要打得開；/ 開頭的是連到說明書以外（例如回到系統），不檢查。部署後的 check-online.sh 也會查，這裡先擋下來。圖由上面的檢查處理。 */
function brokenLinks(files) {
  return Object.entries(files).flatMap(([name, html]) => Array.from(html.matchAll(/href="([^"#]+)[^"]*"/g), (found) => found[1])
    .filter((href, i, all) => all.indexOf(href) === i && !/^(https?:|data:|\/)/.test(href) && !files[href])
    .map((href) => `${name}：連結打不開 ${href}（手冊連到別的手冊時寫成 \`manual/<功能>.md\`）`));
}

/** 全部的檢查；回傳問題的清單（空的表示通過）。 */
function check(paths) {
  const problems = [];
  const names = features(paths);
  const known = knownMissing(paths);
  const missing = [];
  for (const feature of names) {
    const where = `manual/${feature}.md`;
    if (!ID.test(feature)) problems.push(`${where}：檔名只能用小寫英文、數字與 -`);
    const text = readText(path.join(paths.manualDir, `${feature}.md`));
    if (SELF_STATUS.test(text.replace(IMAGE_REF, ''))) {
      problems.push(`${where}：不要自己寫圖是真實截圖還是示意圖，由工具判斷`);
    }
    const refs = imageRefs(feature, text);
    const ids = [];
    const mockIds = [];
    const realIds = [];
    for (const ref of refs) {
      if (!ref.id) {
        problems.push(`${where}：圖 ${ref.ref} 不是這份手冊的圖（示意圖寫成 ${feature}/mock/<編號>.png，`
          + `真實截圖寫成 ../docs/manual/${feature}/<編號>.png；編號用小寫英文、數字與 -）`);
        continue;
      }
      if (ids.includes(ref.id)) problems.push(`${where}：圖的編號 ${ref.id} 重複`);
      ids.push(ref.id);
      (ref.kind === 'real' ? realIds : mockIds).push(ref.id);
    }
    const mockDir = path.join(paths.manualDir, feature, 'mock');
    const present = fs.existsSync(mockDir) ? fs.readdirSync(mockDir) : [];
    for (const id of mockIds) {
      for (const ext of ['html', 'png']) {
        if (!present.includes(`${id}.${ext}`)) problems.push(`${where}：缺少示意圖的 manual/${feature}/mock/${id}.${ext}`);
      }
      const html = path.join(mockDir, `${id}.html`);
      if (fs.existsSync(html) && !MOCK_DECISION.test(readText(html))) {
        problems.push(`manual/${feature}/mock/${id}.html：缺少 <meta name="mock-decision" content="D-<編號>">（浮水印用）`);
      }
    }
    for (const file of present) {
      const id = file.replace(/\.(html|png)$/, '');
      if (MOCK_EXTRA.test(file)) continue;
      if (!/\.(html|png)$/.test(file) || !mockIds.includes(id)) {
        problems.push(`manual/${feature}/mock/${file}：手冊沒有引用（多餘的檔案要刪掉）`);
      }
    }
    const script = e2eScript(paths, feature);
    if (realIds.length && !fs.existsSync(script)) {
      const rel = path.relative(paths.root, script).split(path.sep).join('/');
      problems.push(`${where}：直接引用真實截圖（${realIds.join('、')}），但沒有 e2e 手冊腳本 ${rel}（真實截圖要由它拍）`);
      for (const id of realIds) {
        if (!fs.existsSync(realShot(paths, feature, id))) problems.push(`docs/manual/${feature}/${id}.png：缺少真實截圖`);
      }
    }
    if (fs.existsSync(script)) {
      const source = readText(script);
      const shots = shotIds(source);
      const rel = path.relative(paths.root, script).split(path.sep).join('/');
      const imported = Array.from(source.matchAll(/from\s+['"]([^'"]+)['"]/g), (found) => found[1]);
      if (!imported.includes(paths.e2eImport)) {
        problems.push(`${rel}：shot() 要從 '${paths.e2eImport}' import（截圖的位置與樣式由它決定）`);
      }
      for (const id of ids) {
        if (!shots.has(id)) problems.push(`${rel}：沒有 shot(page, '${id}')（手冊的每一張圖都要由 e2e 截圖）`);
        if (!fs.existsSync(realShot(paths, feature, id))) {
          const shot = `docs/manual/${feature}/${id}.png`;
          missing.push(shot);
          if (!known.includes(shot)) problems.push(`${shot}：缺少真實截圖（執行 e2e 手冊腳本產生；還沒有建構的登記在 manual/known-failures.txt）`);
        }
      }
      for (const id of shots) {
        if (!ids.includes(id)) problems.push(`${rel}：shot(page, '${id}') 的編號不在手冊裡`);
      }
    }
  }
  for (const shot of known) {
    if (!missing.includes(shot)) problems.push(`manual/known-failures.txt：${shot} 已經有截圖，或不是手冊的圖，要刪掉這一行`);
  }
  try {
    problems.push(...checkHandbooks(paths, names));
    problems.push(...brokenLinks(published(paths)));
  } catch (error) {
    problems.push(`轉成網頁失敗：${error.message}`);
  }
  if (fs.existsSync(paths.manualDir)) {
    for (const name of fs.readdirSync(paths.manualDir)) {
      // known-failures.d/ 是照裁決分開的登記，不是功能的目錄
      if (fs.statSync(path.join(paths.manualDir, name)).isDirectory() && !names.includes(name) && name !== 'known-failures.d') {
        problems.push(`manual/${name}/：沒有對應的手冊 manual/${name}.md`);
      }
    }
  }
  if (fs.existsSync(paths.publishDir)) {
    for (const name of fs.readdirSync(paths.publishDir)) {
      if (fs.statSync(path.join(paths.publishDir, name)).isDirectory() && !names.includes(name)) problems.push(`docs/manual/${name}/：沒有對應的手冊`);
    }
  }
  return problems;
}

module.exports = { readText, ID, MOCK_DECISION, layout, features, handbooks, imageRefs, shotIds, publish, published, writePublished, check };
