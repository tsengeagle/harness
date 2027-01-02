#!/usr/bin/env node
'use strict';
// 由 HTTP 契約產生前端的 TypeScript 型別。
//   node harness-core/contract/generate.js --specs <specs 目錄> --out <型別檔>
//   node harness-core/contract/generate.js --specs <specs 目錄> --stdout
// 結束碼：0 已產生，1 契約有問題，2 參數不對。要讓人知道但不擋下的事（例如同一個端點在兩個目錄各寫了一次）印在錯誤輸出。
const fs = require('fs');
const path = require('path');
const { ContractError, loadSpecs, generate } = require('./contract-types');

function main(argv) {
  let specsDir = null;
  let outFile = null;
  let stdout = false;
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--stdout') stdout = true;
    else if (arg === '--specs' && i + 1 < argv.length) specsDir = path.resolve(argv[++i]);
    else if (arg === '--out' && i + 1 < argv.length) outFile = path.resolve(argv[++i]);
    else {
      console.error(`不認得的參數：${arg}`);
      return 2;
    }
  }
  if (specsDir === null || (outFile === null) === !stdout) {
    console.error('用法：generate.js --specs <specs 目錄> (--out <型別檔> | --stdout)');
    return 2;
  }
  let text;
  const notes = [];
  try {
    text = generate(loadSpecs(specsDir), notes);
  } catch (error) {
    if (!(error instanceof ContractError)) throw error;
    console.error(`契約有問題，沒有產生型別：${error.message}`);
    return 1;
  }
  for (const note of notes) console.error(`注意：${note}`);
  if (stdout) {
    process.stdout.write(text);
    return 0;
  }
  fs.mkdirSync(path.dirname(outFile), { recursive: true });
  fs.writeFileSync(outFile, text, 'utf8');
  console.log(`已產生 ${path.relative(process.cwd(), outFile)}`);
  return 0;
}

process.exitCode = main(process.argv.slice(2));
