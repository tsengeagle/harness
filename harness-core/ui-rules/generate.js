#!/usr/bin/env node
'use strict';
// 用法（在 repo 的根目錄執行）：
//   node harness-core/ui-rules/generate.js --out <產生的檔案> [--check]
//     [--repo .] [--specs-ui specs-ui] [--specs specs] [--manifest law/manifest.txt]
// 有 --check 時只比對，產生的結果與檔案不同就以 1 結束。兩種都會檢查格式與出處。
// 還沒有任何一頁時不產生檔案；--check 要求檔案不存在。
const fs = require('fs');
const path = require('path');
const { UiRulesError, readAll, repoSources, checkSourcesExist, generate } = require('./ui-rules');

const DEFAULTS = { repo: '.', 'specs-ui': 'specs-ui', specs: 'specs', manifest: 'law/manifest.txt', out: null };

function parseArgs(argv) {
  const options = { ...DEFAULTS, check: false };
  for (let i = 0; i < argv.length; i++) {
    const name = argv[i].replace(/^--/, '');
    if (argv[i] === '--check') options.check = true;
    else if (argv[i].startsWith('--') && name in DEFAULTS && argv[i + 1] !== undefined) options[name] = argv[++i];
    else throw new UiRulesError(`不認得的參數，或缺少值：${argv[i]}`);
  }
  if (!options.out) throw new UiRulesError('要用 --out 指定產生的檔案');
  return options;
}

function main(argv) {
  let options, text, unchecked;
  try {
    options = parseArgs(argv);
    const pages = readAll(path.join(options.repo, options['specs-ui']));
    unchecked = pages.length ? checkSourcesExist(pages, repoSources(options.repo, options)) : [];
    text = generate(pages, options['specs-ui']);
  } catch (error) {
    if (!(error instanceof UiRulesError)) throw error;
    console.error(`頁面行為的規則有問題：\n${error.message}`);
    return 1;
  }
  if (unchecked.length) {
    console.log(`有 ${unchecked.length} 個出處指向後端的規則。這個 repo 沒有 ${options.specs}/，沒有核對`);
  }
  const out = path.join(options.repo, options.out);
  if (options.check) {
    // 換行一律當成 LF：Windows 的 core.autocrlf 簽出是 CRLF，CI 是 LF
    const current = fs.existsSync(out) ? fs.readFileSync(out, 'utf8').replace(/\r\n/g, '\n') : null;
    if (current !== text) {
      console.error(text === null
        ? `還沒有任何一頁規則，${options.out} 不應該存在`
        : `${options.out} 與 ${options['specs-ui']}/ 不同步：拿掉 --check 重新產生`);
      return 1;
    }
    console.log(text === null ? '頁面行為的規則：還沒有任何一頁' : '頁面行為的規則：已同步');
    return 0;
  }
  if (text === null) {
    if (fs.existsSync(out)) fs.unlinkSync(out);
    console.log('還沒有任何一頁規則，不產生檔案');
    return 0;
  }
  fs.mkdirSync(path.dirname(out), { recursive: true });
  fs.writeFileSync(out, text);
  console.log(`已產生 ${options.out}`);
  return 0;
}

process.exitCode = main(process.argv.slice(2));
