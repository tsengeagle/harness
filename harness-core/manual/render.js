'use strict';
// 示意圖：把 manual/<功能>/mock/<編號>.html 畫成同名的 PNG，蓋上「示意圖（D-<編號>，尚未建構）」的浮水印。
// HTML 照元件的模板寫；這裡在 <head> 最前面加上前端的全域樣式（設定的 mock_styles；沒有設定而專案是 Angular 時，用 angular.json 的 styles），
// 相對路徑以 mock/ 目錄為準（例如 <link href="../../../src/app/.../x.component.css">）。
// 拍的是 [data-mock-frame] 那一塊（沒有就整頁）；[data-mock-highlight] 的元素加上與 e2e 截圖相同的橘色框。
// 畫面條件與 e2e 相同：1440×900、zh-TW、Asia/Taipei、等字型、停用動畫。
const fs = require('fs');
const os = require('os');
const path = require('path');
const { pathToFileURL } = require('url');
const { MOCK_DECISION } = require('./manual');

/** 示意圖要套用的全域樣式：設定的 mock_styles；沒有設定時，Angular 專案用 angular.json 的 styles，其他專案沒有。 */
function appStyles(root, configured) {
  let files = configured;
  if (!files) {
    const angular = path.join(root, 'angular.json');
    if (!fs.existsSync(angular)) return [];
    const config = JSON.parse(fs.readFileSync(angular, 'utf8'));
    const project = config.projects[config.defaultProject || Object.keys(config.projects)[0]];
    files = (project.architect.build.options.styles || []).map((entry) => (typeof entry === 'string' ? entry : entry.input));
  }
  for (const file of files) if (!fs.existsSync(path.join(root, file))) throw new Error(`示意圖的樣式不存在：${file}`);
  return files.map((file) => pathToFileURL(path.join(root, file)).href);
}

async function render(paths, feature) {
  const { chromium } = require('@playwright/test');
  const mockDir = path.join(paths.manualDir, feature, 'mock');
  const files = fs.existsSync(mockDir) ? fs.readdirSync(mockDir).filter((f) => f.endsWith('.html')).sort() : [];
  if (!files.length) {
    console.log(`manual/${feature}/mock/ 沒有示意圖`);
    return;
  }
  const executablePath = process.env['PLAYWRIGHT_CHROMIUM_EXECUTABLE'];
  const browser = await chromium.launch(executablePath ? { executablePath } : {});
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, locale: 'zh-TW', timezoneId: 'Asia/Taipei',
    reducedMotion: 'reduce',
  });
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'manual-mock-'));
  try {
    const head = `<base href="${pathToFileURL(mockDir).href}/">`
      + appStyles(paths.root, paths.config.mockStyles).map((href) => `<link rel="stylesheet" href="${href}">`).join('');
    for (const file of files) {
      const source = fs.readFileSync(path.join(mockDir, file), 'utf8');
      const decision = (MOCK_DECISION.exec(source) || [])[1];
      if (!decision) throw new Error(`manual/${feature}/mock/${file} 缺少 <meta name="mock-decision" content="D-<編號>">`);
      const page = await context.newPage();
      const tempFile = path.join(temp, file);
      fs.writeFileSync(tempFile, source.replace(/<head>/i, `<head>${head}`));
      await page.goto(pathToFileURL(tempFile).href, { waitUntil: 'load' });
      await page.evaluate(() => document.fonts.ready);
      await page.addStyleTag({ content: '*,*::before,*::after{transition:none!important;animation:none!important}' });
      await page.evaluate((label) => {
        for (const el of document.querySelectorAll('[data-mock-highlight]')) {
          el.style.outline = '3px solid #e8590c';
          el.style.outlineOffset = '2px';
        }
        const frame = document.querySelector('[data-mock-frame]') || document.body;
        if (getComputedStyle(frame).position === 'static') frame.style.position = 'relative';
        const mark = document.createElement('div');
        mark.setAttribute('aria-hidden', 'true');
        mark.style.cssText = 'position:absolute;inset:0;pointer-events:none;overflow:hidden;z-index:2147483647;'
          + 'display:flex;align-items:center;justify-content:center;';
        const text = document.createElement('div');
        text.textContent = label;
        text.style.cssText = 'transform:rotate(-18deg);font:700 44px sans-serif;color:rgba(220,53,69,.22);'
          + 'border:4px solid rgba(220,53,69,.22);padding:8px 28px;white-space:nowrap;';
        mark.appendChild(text);
        frame.appendChild(mark);
      }, `示意圖（${decision}，尚未建構）`);
      const frame = await page.$('[data-mock-frame]');
      const out = path.join(mockDir, file.replace(/\.html$/, '.png'));
      if (frame) await frame.screenshot({ path: out, animations: 'disabled' });
      else await page.screenshot({ path: out, fullPage: true, animations: 'disabled' });
      await page.close();
      console.log(`已產生 manual/${feature}/mock/${path.basename(out)}`);
    }
  } finally {
    await browser.close();
    fs.rmSync(temp, { recursive: true, force: true });
  }
}

module.exports = { render, appStyles };
