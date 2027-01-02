#!/usr/bin/env node
'use strict';
// 前端有沒有跟上 HTTP 契約。
//   node harness-core/contract/check.js --specs <specs 目錄> --frontend <前端的目錄> [--types <型別檔，相對於前端的目錄>]
// 型別檔預設是 src/app/contract/http-contract.generated.ts。檢查兩件事，有問題以 1 結束：
//   1. 提交的型別檔與現行契約不同的地方，要與 <前端>/contract-lag.txt 完全相同。
//   2. 前端呼叫的端點裡沒有假回應的形狀，要與 <前端>/contract-coverage-gaps.txt 完全相同。
// 結束碼：0 通過，1 未通過或沒有辦法檢查，2 參數不對。
const path = require('path');
const { ContractError, loadSpecs, generate } = require('./contract-types');
const { CheckError, check } = require('./contract-check');

function main(argv) {
  let frontendRoot = null;
  let specsDir = null;
  let types = null;
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === '--specs' && i + 1 < argv.length) specsDir = path.resolve(argv[++i]);
    else if (arg === '--frontend' && i + 1 < argv.length) frontendRoot = path.resolve(argv[++i]);
    else if (arg === '--types' && i + 1 < argv.length) types = argv[++i];
    else {
      console.error(`不認得的參數：${arg}`);
      return 2;
    }
  }
  if (specsDir === null || frontendRoot === null) {
    console.error('用法：check.js --specs <specs 目錄> --frontend <前端的目錄> [--types <型別檔>]');
    return 2;
  }
  let result;
  const notes = [];
  try {
    result = check(frontendRoot, generate(loadSpecs(specsDir), notes), types ? { types } : {});
  } catch (error) {
    if (!(error instanceof ContractError) && !(error instanceof CheckError)) throw error;
    console.error(`沒有辦法檢查：${error.message}`);
    return 1;
  }
  for (const note of notes) console.log(`注意：${note}`);
  console.log(`契約檢查：前端呼叫的端點 ${result.called.length} 個；落後 ${result.lagging.length} 項；沒有假回應的形狀 ${result.gaps.length} 個`);
  for (const key of result.lagging) console.log(`  落後：${key}`);
  for (const key of result.gaps) console.log(`  沒有假回應：${key}`);
  if (result.problems.length === 0) {
    console.log('結果：通過');
    return 0;
  }
  for (const problem of result.problems) console.error(`  [未通過] ${problem}`);
  console.error('結果：未通過');
  return 1;
}

process.exitCode = main(process.argv.slice(2));
