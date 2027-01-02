#!/usr/bin/env node
'use strict';
// 用法（在 repo 的根目錄執行）。設定見同目錄的 README.md：
//   node harness-core/manual/manual-cli.js check              檢查手冊、說明書、示意圖、e2e 截圖；有問題時以 1 結束（CI 跑這個）
//   node harness-core/manual/manual-cli.js publish            產生手冊的網頁 docs/manual/<功能>.html，以及說明書的網頁與
//                                                     入口 index.html。不提交；npm run build 之前會自動執行，
//                                                     打包的映像是 Node 14，這裡不能用比較新的功能
//   node harness-core/manual/manual-cli.js render [<功能>]    從 manual/<功能>/mock/*.html 產生示意圖的 PNG（要 Playwright 的 Chromium）
//   node harness-core/manual/manual-cli.js e2e <功能>         執行 e2e/<功能>-manual.spec.ts（設定檔預設是 playwright.manual.config.ts），
//                                                     真實截圖存到 docs/manual/<功能>/，成功後產生網頁；
//                                                     手冊還沒寫、只有 e2e 手冊腳本時也可以執行
const fs = require('fs');
const path = require('path');
const manual = require('./manual');

async function main([command, ...rest]) {
  const paths = manual.layout(path.resolve(__dirname, '..', '..'));
  if (command === 'check') {
    const problems = manual.check(paths);
    for (const problem of problems) console.error(`  ${problem}`);
    console.log(problems.length ? `操作手冊：問題 ${problems.length} 個` : `操作手冊：通過（手冊 ${manual.features(paths).length} 份、說明書 ${manual.handbooks(paths).filter((book) => book.name !== 'index').length} 本）`);
    return problems.length ? 1 : 0;
  }
  if (command === 'publish') {
    console.log(`說明書的網頁：更新 ${manual.writePublished(paths).length} 個`);
    return 0;
  }
  if (command === 'render') {
    const { render } = require('./render');
    const targets = rest.length ? rest : manual.features(paths);
    for (const feature of targets) await render(paths, feature);
    return 0;
  }
  if (command === 'e2e') {
    const [feature, ...extra] = rest;
    // 手冊還沒立法、但畫面已經存在的功能：先有 e2e 手冊腳本，拍好真實截圖，再在修法裡寫手冊
    const known = manual.features(paths).includes(feature)
      || (manual.ID.test(feature || '') && fs.existsSync(path.join(paths.e2eDir, `${feature}-manual.spec.ts`)));
    if (!feature || !known) {
      console.error(`用法：node harness-core/manual/manual-cli.js e2e <功能>（manual/<功能>.md 或 e2e/<功能>-manual.spec.ts 要存在）`);
      return 2;
    }
    const { spawnSync } = require('child_process');
    const env = {
      ...process.env,
      HARNESS_MANUAL_FEATURE: feature,
      HARNESS_MANUAL_SHOTS: path.join(paths.publishDir, feature),
      HARNESS_MANUAL_STYLE: paths.config.screenshotStyle,
    };
    const run = spawnSync('npx', ['playwright', 'test', '-c', paths.config.playwrightConfig, ...extra],
      { cwd: paths.root, env, stdio: 'inherit', shell: process.platform === 'win32' });
    if (run.status !== 0) return run.status || 1;
    return main(['publish']);
  }
  console.error('用法：node harness-core/manual/manual-cli.js check | publish | render [<功能>] | e2e <功能>');
  return 2;
}

main(process.argv.slice(2)).then((code) => { process.exitCode = code; }, (error) => {
  console.error(error);
  process.exitCode = 1;
});
