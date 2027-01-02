'use strict';
// node --test harness-core/ui-rules/ui-rules.test.js（Node 18 以上，要有 js-yaml）
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');
const { UiRulesError, readRules } = require('./ui-rules');

const GOOD = `spec_version: 1
kind: ui-rules
page: UI-009
component: x
sources: []
rules:
  - { id: R-01, text: t, source: [{ decision: D-001 }] }
examples:
  columns: [a, b]
  rows:
    - [1, null]
`;
const RULE = '  - { id: R-01, text: t, source: [{ decision: D-001 }] }';

// --- 格式 ---

for (const [name, text, message] of [
  ['unknown top-level field', GOOD + 'extra: 1\n', '不認得的欄位 extra'],
  ['wrong kind', GOOD.replace('kind: ui-rules', 'kind: rules'), 'kind 必須是 ui-rules'],
  ['row of the wrong length', GOOD.replace('- [1, null]', '- [1]'), 'rows[0] 的長度與 columns 不同'],
  ['duplicate rule', GOOD.replace(RULE, `${RULE}\n${RULE}`), '規則 R-01 重複'],
  ['missing examples', GOOD.replace(/examples:[\s\S]*/, ''), '缺少欄位 examples'],
  ['rule without a source', GOOD.replace(', source: [{ decision: D-001 }]', ''), '規則 R-01 要有 source'],
  ['rule with an empty source', GOOD.replace('[{ decision: D-001 }]', '[]'), '規則 R-01 要有 source'],
  ['source that is not a list', GOOD.replace('[{ decision: D-001 }]', 'D-001'), '規則 R-01 的 source 必須是清單'],
  ['misspelled source field', GOOD.replace('decision: D-001', 'decison: D-001'), '其中一種'],
  ['two kinds in one source item', GOOD.replace('decision: D-001', 'decision: D-001, rule: R-01'), '其中一種'],
  ['section without a doc', GOOD.replace('decision: D-001', 'decision: D-001, section: x'), '其中一種'],
  ['misspelled field in sources of the file', GOOD.replace('sources: []', 'sources: [{ decison: D-001 }]'), 'sources 的每一項']
]) {
  test(`rejects ${name}`, () => {
    assert.throws(() => readRules(text, 'f'), err => err instanceof UiRulesError && err.message.includes(message));
  });
}

test('does not build arbitrary objects from yaml', () => {
  assert.throws(() => readRules(GOOD.replace('component: x', "component: !!js/function 'function () {}'"), 'f'));
});

// --- 整個指令 ---

const withSource = source => GOOD.replace('{ decision: D-001 }', source);
const OTHER = GOOD.replace('id: R-01', 'id: S-UI-01');

/** 在暫存目錄做一個最小的 repo 並執行 generate.js。 */
function repo(t, pages, { specs = true, log = '# 裁決\n\n## D-001 — 第一條\n\n### D-900 是內文的小標題\n\n見 D-901。\n' } = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ui-rules-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const write = (rel, text) => {
    fs.mkdirSync(path.dirname(path.join(root, rel)), { recursive: true });
    fs.writeFileSync(path.join(root, rel), text);
  };
  write('law/manifest.txt', '# 清冊\n@decision-log records/decisions.md\n');
  write('records/decisions.md', log);
  write('docs/ui.md', '');
  if (specs) {
    write('specs/loan/model.yaml', 'invariants:\n  - { id: LN-INV-01, text: t }\n');
    write('specs/loan/usecases.yaml', 'usecases:\n  - name: Borrow\n    rules:\n      - { id: LN-BOR-01, when: t }\n');
    write('specs/loan/examples.yaml', 'examples:\n  - { input: { id: LN-FAKE-01 } }\n');
  }
  for (const [name, text] of Object.entries(pages)) write(`specs-ui/${name}/rules.yaml`, text);
  return {
    root, write,
    out: path.join(root, 'src/rules.ts'),
    run(...args) {
      const done = spawnSync(process.execPath, [path.join(__dirname, 'generate.js'), '--repo', root, '--out', 'src/rules.ts', ...args], { encoding: 'utf8' });
      return { code: done.status, text: done.stdout + done.stderr };
    }
  };
}

test('generates data without sources, and --check finds changes', t => {
  const r = repo(t, { b: OTHER, a: withSource('{ decision: D-001 }, { rule: S-UI-01 }, { rule: LN-INV-01 }, { rule: LN-BOR-01 }, { doc: docs/ui.md, section: §1 }') });
  assert.strictEqual(r.run('--check').code, 1);
  assert.strictEqual(r.run().code, 0);
  const text = fs.readFileSync(r.out, 'utf8');
  const data = JSON.parse(text.slice(text.indexOf('{'), text.lastIndexOf(' as const')));
  assert.deepStrictEqual(Object.keys(data), ['a', 'b']);
  assert.deepStrictEqual(data.a, { page: 'UI-009', component: 'x', rules: [{ id: 'R-01', text: 't' }], rows: [{ a: 1, b: null }] });
  assert.strictEqual(r.run('--check').code, 0);
  fs.writeFileSync(r.out, text.replace(/\n/g, '\r\n'));
  assert.strictEqual(r.run('--check').code, 0, 'CRLF 不算不同');
  r.write('specs-ui/a/rules.yaml', GOOD.replace('text: t', 'text: changed'));
  const changed = r.run('--check');
  assert.strictEqual(changed.code, 1);
  assert.match(changed.text, /不同步/);
});

for (const [name, source, message] of [
  ['a decision that does not exist', '{ decision: D-999 }', '規則 R-01 指向不存在的裁決 D-999'],
  ['a decision that is only a heading inside another one', '{ decision: D-900 }', '指向不存在的裁決 D-900'],
  ['a decision that is only mentioned', '{ decision: D-901 }', '指向不存在的裁決 D-901'],
  ['a missing frontend rule', '{ rule: S-UI-09 }', '指向不存在的規則 S-UI-09'],
  ['a missing backend rule', '{ rule: LN-INV-09 }', '指向不存在的規則 LN-INV-09'],
  ['an id that is only example data', '{ rule: LN-FAKE-01 }', '指向不存在的規則 LN-FAKE-01'],
  ['a missing document', '{ doc: docs/none.md }', '指向不存在的文件 docs/none.md'],
  ['a directory instead of a document', '{ doc: docs }', '指向不存在的文件 docs']
]) {
  test(`rejects ${name}`, t => {
    const done = repo(t, { a: withSource(source), b: OTHER }).run('--check');
    assert.strictEqual(done.code, 1);
    assert.ok(done.text.includes(message), done.text);
  });
}

test('sources of the file are checked, and every problem is listed', t => {
  const text = withSource('{ decision: D-998 }').replace('sources: []', 'sources: [{ decision: D-999 }]');
  const done = repo(t, { a: text }).run('--check');
  assert.ok(done.text.includes('sources 指向不存在的裁決 D-999') && done.text.includes('D-998'), done.text);
});

test('without backend specs, only frontend rules are checked and the rest is reported', t => {
  const good = repo(t, { a: withSource('{ rule: LN-INV-99 }'), b: OTHER }, { specs: false }).run();
  assert.strictEqual(good.code, 0, good.text);
  assert.match(good.text, /有 1 個出處指向後端的規則.*沒有核對/);
  const bad = repo(t, { a: withSource('{ rule: S-UI-09 }'), b: OTHER }, { specs: false }).run();
  assert.strictEqual(bad.code, 1);
  assert.ok(bad.text.includes('指向不存在的規則 S-UI-09'), bad.text);
});

test('no pages means no generated file', t => {
  const r = repo(t, {});
  assert.strictEqual(r.run('--check').code, 0);
  r.write('src/rules.ts', 'old');
  assert.strictEqual(r.run('--check').code, 1);
  assert.strictEqual(r.run().code, 0);
  assert.ok(!fs.existsSync(r.out));
});

test('a manifest without a decision log, or an unknown option, is an error', t => {
  const r = repo(t, { a: GOOD });
  assert.strictEqual(r.run('--chek').code, 1);
  r.write('law/manifest.txt', '# 空的\n');
  const done = r.run();
  assert.strictEqual(done.code, 1);
  assert.match(done.text, /沒有 @decision-log/);
});
