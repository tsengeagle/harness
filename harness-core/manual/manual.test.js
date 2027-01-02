'use strict';
// node --test harness-core/manual/manual.test.js
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const manual = require('./manual');

const META = '<html><head><meta name="mock-decision" content="D-006"></head><body></body></html>';

// 入口要列出每一份手冊；測試沒有自己準備時用這一份
const INDEX = '# 說明書\n\n[Demo](../manual/demo.md)\n';
const CONFIG = { 'manual/config.json': JSON.stringify({ site_name: 'Acme 說明書', home_label: '回到 Acme', home_url: '/app/' }) };

function repo(input) {
  const files = 'manual/demo.md' in input ? { 'handbook/index.md': INDEX, ...input } : input;
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'manual-test-'));
  for (const [file, text] of Object.entries(files)) {
    fs.mkdirSync(path.dirname(path.join(root, file)), { recursive: true });
    fs.writeFileSync(path.join(root, file), text);
  }
  return manual.layout(root, path.join(root, 'harness-core', 'manual'));
}

function withPublished(paths) {
  manual.writePublished(paths);
  return paths;
}

const htmlOf = (paths, name) => fs.readFileSync(path.join(paths.publishDir, `${name}.html`), 'utf8');
const NOT_ONLINE = '這個功能還沒有上線，圖是示意圖';

const BASE = {
  'manual/README.md': '# 說明',
  'manual/demo.md': '# Demo\n\n![第一步](demo/mock/d01-open.png)\n\n![第二步](demo/mock/d02-filter.png)\n',
  'manual/demo/mock/d01-open.html': META,
  'manual/demo/mock/d01-open.png': 'png',
  'manual/demo/mock/d02-filter.html': META,
  'manual/demo/mock/d02-filter.png': 'png',
};

test('沒有手冊時通過', () => {
  assert.deepStrictEqual(manual.check(repo({ 'manual/README.md': '# 說明' })), []);
});

test('示意圖齊全時通過；網頁在標題下面說明還沒有上線，並放示意圖', () => {
  const paths = withPublished(repo(BASE));
  assert.deepStrictEqual(manual.check(paths), []);
  const html = htmlOf(paths, 'demo');
  assert.match(html, new RegExp(`<h1>Demo</h1>\n<blockquote>\n<p>${NOT_ONLINE}。</p>`));
  assert.match(html, new RegExp(`<img src="data:image/png;base64,${Buffer.from('png').toString('base64')}" alt="第一步（示意圖）">`));
});

test('手冊不能自己寫圖是真實截圖還是示意圖', () => {
  for (const text of ['圖是真實截圖。', '目前是示意圖。']) {
    const problems = manual.check(repo({ ...BASE, 'manual/demo.md': `${BASE['manual/demo.md']}\n${text}\n` }));
    assert.deepStrictEqual(problems, ['manual/demo.md：不要自己寫圖是真實截圖還是示意圖，由工具判斷']);
  }
});

test('還沒有建構的截圖登記在 known-failures.txt；沒有登記、登記了卻有截圖都不通過', () => {
  const files = {
    ...BASE,
    'e2e/demo-manual.spec.ts': "import { shot } from '../harness-core/manual/e2e';\nawait shot(page, 'd01-open');\nawait shot(page, 'd02-filter');\n",
    'docs/manual/demo/d01-open.png': 'real',
  };
  const known = (text) => manual.check(repo({ ...files, 'manual/known-failures.txt': `# 說明\n${text}` }));
  assert.ok(known('').some((p) => p.includes('d02-filter.png：缺少真實截圖')));
  assert.deepStrictEqual(known('D-034  docs/manual/demo/d02-filter.png\n'), []);
  for (const stale of ['d01-open', 'gone']) {
    const problems = known(`D-034  docs/manual/demo/d02-filter.png\nD-034  docs/manual/demo/${stale}.png\n`);
    assert.strictEqual(problems.length, 1);
    assert.match(problems[0], new RegExp(`${stale}\\.png 已經有截圖，或不是手冊的圖`));
  }
  assert.throws(() => known('docs/manual/demo/d02-filter.png\n'), /要寫成/);
});

test('登記照裁決分開：manual/known-failures.d/D-<編號>.txt 和舊檔一起算', () => {
  const files = {
    ...BASE,
    'e2e/demo-manual.spec.ts': "import { shot } from '../harness-core/manual/e2e';\nawait shot(page, 'd01-open');\nawait shot(page, 'd02-filter');\n",
    'docs/manual/demo/d01-open.png': 'real',
    'manual/known-failures.txt': '# 舊的\n',
  };
  const part = (text) => manual.check(repo({ ...files, 'manual/known-failures.d/D-070.txt': text, 'manual/known-failures.d/README.md': '不是登記' }));
  assert.deepStrictEqual(part('# 這一筆登記的\nD-070  docs/manual/demo/d02-filter.png\n'), []);
  assert.ok(part('').some((p) => p.includes('d02-filter.png：缺少真實截圖')));
  assert.throws(() => part('docs/manual/demo/d02-filter.png\n'), /manual\/known-failures\.d\/D-070\.txt：要寫成/);
});

test('缺少 PNG、HTML 或浮水印的裁決時不通過', () => {
  const files = { ...BASE, 'manual/demo/mock/d02-filter.html': '<html></html>' };
  delete files['manual/demo/mock/d01-open.png'];
  const problems = manual.check(repo(files));
  assert.ok(problems.some((p) => p.includes('d01-open.png')));
  assert.ok(problems.some((p) => p.includes('d02-filter.html') && p.includes('mock-decision')));
});

test('引用別的圖、編號重複、多餘的示意圖都不通過', () => {
  const files = {
    ...BASE,
    'manual/demo.md': '![a](demo/mock/d01-open.png)\n![b](demo/mock/d01-open.png)\n![c](other/x.png)\n![d](demo/mock/Bad_Name.png)\n',
    'manual/demo/mock/extra.html': META,
    'manual/demo/mock/style.css': 'body{}',
  };
  const problems = manual.check(repo(files));
  assert.ok(problems.some((p) => p.includes('d01-open') && p.includes('重複')));
  assert.ok(problems.some((p) => p.includes('other/x.png')));
  assert.ok(problems.some((p) => p.includes('Bad_Name.png')));
  assert.ok(problems.some((p) => p.includes('extra.html') && p.includes('沒有引用')));
  assert.ok(problems.some((p) => p.includes('d02-filter.png') && p.includes('沒有引用')));
  assert.ok(!problems.some((p) => p.includes('style.css')));
});

test('有 e2e 手冊腳本時，每個編號都要有 shot() 與真實截圖，腳本不能多拍', () => {
  const files = {
    ...BASE,
    'e2e/demo-manual.spec.ts': "import { shot } from '../harness-core/manual/e2e';\nawait shot(page, 'd01-open');\nawait shot(page, \"d03-extra\", button);\n",
    'docs/manual/demo/d01-open.png': 'real',
  };
  const problems = manual.check(repo(files));
  assert.ok(problems.some((p) => p.includes("shot(page, 'd02-filter')")));
  assert.ok(problems.some((p) => p.includes('docs/manual/demo/d02-filter.png')));
  assert.ok(problems.some((p) => p.includes("'d03-extra'") && p.includes('不在手冊')));
  assert.ok(!problems.some((p) => p.includes('d01-open')));
});

test('真實截圖齊全時通過，網頁改用真實截圖，不加說明', () => {
  const files = {
    ...BASE,
    'e2e/demo-manual.spec.ts': "import { expectE2eBackend, shot } from '../harness-core/manual/e2e';\nawait shot(page, 'd01-open');\nawait shot(page, 'd02-filter');\n",
    'docs/manual/demo/d01-open.png': 'real',
    'docs/manual/demo/d02-filter.png': 'real',
  };
  const paths = withPublished(repo(files));
  assert.deepStrictEqual(manual.check(paths), []);
  const html = htmlOf(paths, 'demo');
  assert.match(html, /<img src="demo\/d01-open\.png" alt="第一步">/);
  assert.doesNotMatch(html, /示意圖|還沒有上線/);
});

test('沒有手冊的示意圖目錄或截圖目錄不通過', () => {
  const files = { ...BASE, 'manual/ghost/mock/a.html': META, 'docs/manual/old/a.png': 'x' };
  const problems = manual.check(repo(files));
  assert.ok(problems.some((p) => p.includes('manual/ghost/')));
  assert.ok(problems.some((p) => p.includes('docs/manual/old/')));
});

test('CRLF 簽出的手冊也通過，產生的網頁相同（Windows 的 core.autocrlf）', () => {
  const paths = withPublished(repo(BASE));
  const file = path.join(paths.manualDir, 'demo.md');
  fs.writeFileSync(file, fs.readFileSync(file, 'utf8').replace(/\n/g, '\r\n'));
  assert.deepStrictEqual(manual.check(paths), []);
  assert.deepStrictEqual(manual.writePublished(paths), []);
});

test('e2e 手冊腳本沒有從 harness-core/manual/e2e import shot() 時不通過', () => {
  const files = {
    ...BASE,
    'e2e/demo-manual.spec.ts': "async function shot(page, id) {}\nawait shot(page, 'd01-open');\nawait shot(page, 'd02-filter');\n",
    'docs/manual/demo/d01-open.png': 'real',
    'docs/manual/demo/d02-filter.png': 'real',
  };
  const problems = manual.check(repo(files));
  assert.ok(problems.some((p) => p.includes("'../harness-core/manual/e2e'")));
});

// D-008：畫面已經存在的圖直接引用真實截圖
const REAL = {
  'manual/README.md': '# 說明',
  'manual/demo.md': '# Demo\n\n![現有畫面](../docs/manual/demo/d01-open.png)\n\n![新畫面](demo/mock/d02-filter.png)\n',
  'manual/demo/mock/d02-filter.html': META,
  'manual/demo/mock/d02-filter.png': 'png',
};

test('真實截圖與示意圖混用：缺一張就說明還沒有上線，有真實截圖的照樣用真實截圖', () => {
  const files = {
    ...REAL,
    'e2e/demo-manual.spec.ts': "import { shot } from '../harness-core/manual/e2e';\nawait shot(page, 'd01-open');\nawait shot(page, 'd02-filter');\n",
    'docs/manual/demo/d01-open.png': 'real',
  };
  const paths = withPublished(repo(files));
  // 有 e2e 手冊腳本時，示意圖的編號也要有真實截圖：只差 d02-filter 的那一張
  assert.deepStrictEqual(manual.check(paths), ['docs/manual/demo/d02-filter.png：缺少真實截圖（執行 e2e 手冊腳本產生；還沒有建構的登記在 manual/known-failures.txt）']);
  const html = htmlOf(paths, 'demo');
  assert.ok(html.includes(NOT_ONLINE));
  assert.match(html, /<img src="demo\/d01-open\.png" alt="現有畫面">/);
  assert.match(html, /<img src="data:image\/png;base64,[^"]+" alt="新畫面（示意圖）">/);
});

test('只用真實截圖的手冊：截圖齊全時通過，不需要示意圖', () => {
  const files = {
    'manual/demo.md': '![a](../docs/manual/demo/d01-open.png)\n![b](../docs/manual/demo/d02-filter.png)\n',
    'e2e/demo-manual.spec.ts': "import { shot } from '../harness-core/manual/e2e';\nawait shot(page, 'd01-open');\nawait shot(page, 'd02-filter');\n",
    'docs/manual/demo/d01-open.png': 'real',
    'docs/manual/demo/d02-filter.png': 'real',
  };
  assert.deepStrictEqual(manual.check(repo(files)), []);
});

test('直接引用真實截圖但沒有 e2e 手冊腳本、或截圖不存在時不通過', () => {
  const noScript = manual.check(repo({ ...REAL, 'docs/manual/demo/d01-open.png': 'real' }));
  assert.ok(noScript.some((p) => p.includes('e2e/demo-manual.spec.ts') && p.includes('d01-open')));
  const noShot = manual.check(repo({
    ...REAL,
    'e2e/demo-manual.spec.ts': "import { shot } from '../harness-core/manual/e2e';\nawait shot(page, 'd01-open');\nawait shot(page, 'd02-filter');\n",
  }));
  assert.ok(noShot.some((p) => p.includes('docs/manual/demo/d01-open.png')));
  const neither = manual.check(repo(REAL));
  assert.ok(neither.some((p) => p.includes('docs/manual/demo/d01-open.png') && p.includes('缺少真實截圖')));
});

test('真實截圖的編號不能再有示意圖，也不能與示意圖重複', () => {
  const files = {
    ...REAL,
    'manual/demo.md': '![a](../docs/manual/demo/d01-open.png)\n![b](demo/mock/d01-open.png)\n![c](../docs/manual/other/x.png)\n',
    'manual/demo/mock/d01-open.html': META,
    'manual/demo/mock/d01-open.png': 'png',
  };
  const problems = manual.check(repo(files));
  assert.ok(problems.some((p) => p.includes('d01-open') && p.includes('重複')));
  assert.ok(problems.some((p) => p.includes('../docs/manual/other/x.png')));
  assert.ok(problems.some((p) => p.includes('d02-filter.png') && p.includes('沒有引用')));
});

// ── 網頁 ─────────────────────────────────────────────────────────────
const site = require('./site');
const main = (markdown, names = ['demo']) => /<main>\n([\s\S]*)\n<\/main>/.exec(site.page(markdown, names))[1];

test('網頁：標題、段落、粗體、程式碼、連結與圖', () => {
  assert.strictEqual(main('# 甲（操作手冊，D-024）\n\n看 **這裡** 的 `a<b`，見 [說明](https://x.example/a)。\n\n![第一步](demo/d01.png)\n'),
    '<h1>甲（操作手冊，D-024）</h1>\n<p>看 <strong>這裡</strong> 的 <code>a&lt;b</code>，見 <a href="https://x.example/a">說明</a>。</p>\n'
    + '<p><img src="demo/d01.png" alt="第一步"></p>');
  assert.match(site.page('# 甲（操作手冊，D-024）\n', []), /<title>甲 - 說明書<\/title>/);
});

test('網頁：巢狀清單、清單裡的下一行與表格', () => {
  assert.strictEqual(main('# 甲\n\n1. 一\n   續\n   - 子\n2. 二\n\n   ![圖](demo/a.png)\n\n後面'),
    '<h1>甲</h1>\n<ol>\n<li>一<br>\n續\n<ul>\n<li>子</li>\n</ul>\n</li>\n<li>二\n<p><img src="demo/a.png" alt="圖"></p>\n</li>\n</ol>\n<p>後面</p>');
  assert.match(main('# 甲\n\n| a | b |\n|---|---|\n| 1 | `x` |\n'),
    /<thead><tr><th>a<\/th><th>b<\/th><\/tr><\/thead>\n<tbody>\n<tr><td>1<\/td><td><code>x<\/code><\/td><\/tr>/);
});

test('網頁：內容裡的 HTML 只當成文字，不接受危險的連結', () => {
  assert.match(main('# 甲\n\n看 <script>alert(1)</script>'), /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.throws(() => main('# 甲\n\n[x](javascript:alert(1))'), /不支援的連結/);
});

test('網頁：不支援的寫法直接失敗，check 會列出來', () => {
  assert.throws(() => main('# 甲\n\n~~~\ncode\n~~~'), /不支援的寫法/);
  assert.throws(() => main('# 甲\n\n| a | b |\n|---|---|\n| 1 |\n'), /欄數不同/);
  const problems = manual.check(repo({ 'manual/demo.md': '# 甲\n\n<b>x</b>\n' }));
  assert.ok(problems.some((p) => p.includes('轉成網頁失敗')));
});

test('網頁：提到其他手冊時連過去，不存在的不連', () => {
  assert.match(main('# 甲\n\n見 `manual/demo.md`'), /<a href="demo\.html"><code>manual\/demo\.md<\/code><\/a>/);
  assert.doesNotMatch(main('# 甲\n\n見 `manual/other.md`'), /<a /);
});

test('網頁之間的連結打不開時不通過，寫法對的會連過去', () => {
  const other = { 'manual/other.md': '# Other\n', 'handbook/index.md': `${INDEX}\n[Other](../manual/other.md)\n` };
  const check = (text) => manual.check(repo({ ...BASE, ...other, 'manual/demo.md': `${BASE['manual/demo.md']}\n${text}\n` }));
  assert.deepStrictEqual(check('見 `manual/other.md` 與 [GitLab](https://gitlab.example.org/a.md)。'), []);
  assert.deepStrictEqual(check('見 [別的手冊](other.md)。'), ['demo.html：連結打不開 other.md（手冊連到別的手冊時寫成 `manual/<功能>.md`）']);
});

test('產生網頁：只寫有變動的，並清掉以前產生、現在沒有對應的；截圖不動', () => {
  const paths = repo({ ...BASE, 'docs/manual/gone.html': 'x', 'docs/manual/demo.md': 'x', 'docs/manual/demo/d01-open.png': 'real' });
  assert.deepStrictEqual(manual.writePublished(paths).sort(), ['demo.html', 'demo.md', 'gone.html', 'index.html']);
  assert.deepStrictEqual(fs.readdirSync(paths.publishDir).sort(), ['demo', 'demo.html', 'index.html']);
  assert.ok(fs.existsSync(path.join(paths.publishDir, 'demo', 'd01-open.png')));
  assert.match(htmlOf(paths, 'index'), /<a href="demo\.html">Demo<\/a>/);
  assert.deepStrictEqual(manual.writePublished(paths), []);
});

// ── 說明書 ───────────────────────────────────────────────────────────
const book = (extra = '') => `# 甲說明書\n\n${manual.layout(os.tmpdir()).config.chapters.map((title) => `## ${title}\n\n內容\n`).join('\n')}\n${extra}`;
const BOOKS = {
  ...BASE,
  'handbook/README.md': '# 寫作規範',
  ...CONFIG,
  'handbook/index.md': '# Acme 說明書\n\n| 功能 | 說明書 | 手冊 |\n|---|---|---|\n| 甲 | [甲](a.md)、[第 6 章](a.md#6-接入與設定) | [Demo][d] |\n\n[d]: ../manual/demo.md\n',
  'handbook/a.md': book('見 [Demo](../manual/demo.md)、[入口](index.md)、[外面](https://x.example/a)。\n'),
};

test('說明書：入口、說明書與手冊互相連得到，寫作規範不放進網站', () => {
  const paths = withPublished(repo(BOOKS));
  assert.deepStrictEqual(manual.check(paths), []);
  const html = (name) => htmlOf(paths, name.slice(0, -5));
  assert.match(html('index.html'), /<title>Acme 說明書<\/title>[\s\S]*<a href="handbook-a\.html">甲<\/a>、<a href="handbook-a\.html#6-接入與設定">第 6 章<\/a><\/td><td><a href="demo\.html">Demo<\/a>/);
  assert.match(html('handbook-a.html'), /<h2 id="6-接入與設定">6\. 接入與設定<\/h2>/);
  assert.match(html('handbook-a.html'), /<a href="demo\.html">Demo<\/a>、<a href="index\.html">入口<\/a>、<a href="https:\/\/x\.example\/a">外面<\/a>/);
  assert.match(html('demo.html'), /<nav><a href="index\.html">所有說明<\/a><a href="handbook-a\.html">甲說明書<\/a><a href="\/app\/">回到 Acme<\/a><\/nav>/);
  assert.ok(!fs.existsSync(path.join(paths.publishDir, 'handbook-README.html')));
});

test('說明書：每一種錯誤都擋得下來', () => {
  const cases = [
    [{ 'handbook/index.md': '# x\n\n[甲](a.md)\n' }, '沒有列出操作手冊 manual/demo.md'],
    [{ 'handbook/index.md': INDEX }, '沒有列出說明書 handbook/a.md'],
    [{ 'handbook/a.md': book().replace('## 7. 維運', '## 7. 其他') }, '章節要依序是'],
    [{ 'handbook/a.md': book('主機 10.1.2.3\n') }, '不可以寫主機位址 10.1.2.3'],
    [{ 'handbook/a.md': book('[x](b.md)\n') }, '連結不存在 b.md'],
    [{ 'handbook/a.md': book('[x](../manual/gone.md)\n') }, '連結不存在 ../manual/gone.md'],
    [{ 'handbook/a.md': book('[x](../harness.md)\n') }, '連結不存在 ../harness.md'],
    [{ 'handbook/a.md': book('[x](index.md#沒有)\n') }, '章節不存在 index.md#沒有'],
    [{ 'handbook/a.md': book('[x][沒有]\n') }, '沒有定義的連結'],
    [{ 'handbook/a.md': book('```mermaid\nA --> B\n```\n') }, '不支援 mermaid'],
    [{ 'handbook/A_1.md': book() }, '檔名只能用小寫英文'],
  ];
  for (const [change, expected] of cases) {
    const problems = manual.check(repo({ ...BOOKS, ...change }));
    assert.ok(problems.some((p) => p.includes(expected)), `${expected}：${problems.join('；')}`);
  }
  const paths = repo(BOOKS);
  fs.rmSync(path.join(paths.handbookDir, 'index.md'));
  assert.ok(manual.check(paths).some((p) => p.includes('缺少說明書的入口')));
});

test('說明書：連到的手冊缺少真實截圖時，寫出還沒有上線的功能；都有就不寫', () => {
  const waiting = /<blockquote>\n<p>還沒有上線的功能：Demo。<\/p>/;
  const mock = withPublished(repo({ ...BOOKS, 'handbook/b.md': book('沒有連到手冊') }));
  assert.doesNotMatch(htmlOf(mock, 'handbook-b'), /還沒有上線/);
  const real = withPublished(repo({ ...BOOKS, 'docs/manual/demo/d01-open.png': 'real', 'docs/manual/demo/d02-filter.png': 'real' }));
  for (const name of ['handbook-a', 'index']) {
    assert.match(htmlOf(mock, name), waiting);
    assert.doesNotMatch(htmlOf(real, name), /還沒有上線/);
  }
});

test('網頁：流程圖與程式碼區塊，內容只當成文字', () => {
  assert.match(main('# 甲\n\n```flow\n甲 → 乙 →|是<b>| 丙\n```'), /<p><b>甲<\/b><i>→<\/i><b>乙<\/b><i>是&lt;b&gt; →<\/i><b>丙<\/b><\/p>/);
  assert.match(main('# 甲\n\n```yaml\na: "<b>"\n```'), /<pre><code>a: &quot;&lt;b&gt;&quot;<\/code><\/pre>/);
  assert.throws(() => main('# 甲\n\n```flow\n只有一個\n```'), /流程圖的寫法不對/);
  assert.throws(() => main('# 甲\n\n```yaml\na: 1\n'), /沒有結尾/);
});

test('設定：沒有設定檔時用預設，沒有回首頁的連結', () => {
  const paths = withPublished(repo(BASE));
  assert.match(htmlOf(paths, 'demo'), /<title>Demo - 說明書<\/title>/);
  assert.match(htmlOf(paths, 'demo'), /<nav><a href="index\.html">所有說明<\/a><\/nav>/);
  assert.strictEqual(paths.config.playwrightConfig, 'playwright.manual.config.ts');
});

test('設定：章節可以換成專案自己的，空的清單是不檢查', () => {
  const files = (chapters, body) => ({ ...BASE, 'manual/config.json': JSON.stringify({ chapters }),
    'handbook/index.md': `${INDEX}\n[甲](a.md)\n`, 'handbook/a.md': `# 甲\n\n${body}` });
  assert.deepStrictEqual(manual.check(repo(files(['目的', '做法'], '## 1. 目的\n\n## 2. 做法\n'))), []);
  assert.ok(manual.check(repo(files(['目的', '做法'], '## 1. 目的\n'))).some((p) => p.includes('章節要依序是 1. 目的、2. 做法')));
  assert.deepStrictEqual(manual.check(repo(files([], '## 隨便\n'))), []);
});

test('設定：打錯的欄位、型別不對都直接失敗', () => {
  for (const [config, message] of [[{ sitename: 'x' }, /不認得的欄位 sitename/], [{ chapters: '用途' }, /chapters 要是文字的清單/], [{ site_name: 1 }, /site_name 要是文字/]]) {
    assert.throws(() => repo({ ...BASE, 'manual/config.json': JSON.stringify(config) }), message);
  }
});

test('設定：示意圖的樣式用設定的；沒有設定時 Angular 專案讀 angular.json，其他專案沒有', () => {
  const { appStyles } = require('./render');
  const angular = JSON.stringify({ projects: { app: { architect: { build: { options: { styles: ['src/a.css', { input: 'src/b.css' }] } } } } } });
  const paths = repo({ ...BASE, 'angular.json': angular, 'src/a.css': '', 'src/b.css': '', 'src/c.css': '' });
  const names = (list) => list.map((href) => href.slice(href.lastIndexOf('/') + 1));
  assert.deepStrictEqual(names(appStyles(paths.root, null)), ['a.css', 'b.css']);
  assert.deepStrictEqual(names(appStyles(paths.root, ['src/c.css'])), ['c.css']);
  assert.deepStrictEqual(appStyles(repo(BASE).root, null), []);
  assert.throws(() => appStyles(paths.root, ['src/gone.css']), /示意圖的樣式不存在：src\/gone\.css/);
});

test('e2e 手冊腳本要 import 的位置，跟著這個工具放的地方', () => {
  assert.strictEqual(repo(BASE).e2eImport, '../harness-core/manual/e2e');
  const elsewhere = manual.layout(repo(BASE).root, path.join(repo(BASE).root, 'x'));
  assert.ok(elsewhere.e2eImport.endsWith('/x/e2e'));
  const script = { 'e2e/demo-manual.spec.ts': "import { shot } from '../tools/manual/e2e';\nawait shot(page, 'd01-open');\nawait shot(page, 'd02-filter');\n",
    'docs/manual/demo/d01-open.png': 'real', 'docs/manual/demo/d02-filter.png': 'real' };
  const root = repo({ ...BASE, ...script }).root;
  assert.deepStrictEqual(manual.check(manual.layout(root, path.join(root, 'tools', 'manual'))), []);
  assert.ok(manual.check(manual.layout(root, path.join(root, 'harness-core', 'manual'))).some((p) => p.includes("'../harness-core/manual/e2e'")));
});
