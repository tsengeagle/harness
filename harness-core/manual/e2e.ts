// 操作手冊的 e2e 共用的部分：e2e/<功能>-manual.spec.ts 一律從這裡 import。
// 截圖存到 docs/manual/<功能>/<編號>.png（harness-core/manual/manual-cli.js e2e 設定 HARNESS_MANUAL_SHOTS）；
// 框起來的樣式與示意圖（render.js）相同。
import { Locator, Page } from '@playwright/test';
import * as fs from 'fs';
import * as path from 'path';

const ID = /^[a-z0-9][a-z0-9-]*$/;

// 截圖時另外套用的樣式（設定的 screenshot_style）。例如隱藏頁尾的版本，否則換一個提交重拍，每一張都不同
const SCREENSHOT_STYLE = process.env['HARNESS_MANUAL_STYLE'] || undefined;

function shotsDir(): string {
  const dir = process.env['HARNESS_MANUAL_SHOTS'];
  if (!dir) throw new Error('用 node harness-core/manual/manual-cli.js e2e <功能> 執行（HARNESS_MANUAL_SHOTS 沒有設定）');
  fs.mkdirSync(dir, { recursive: true });
  return dir;
}

function instant(isoTime: string): Date {
  const at = new Date(isoTime);
  if (isNaN(at.getTime()) || !/(Z|[+-]\d{2}:\d{2})$/.test(isoTime)) throw new Error(`時間要帶時區：${isoTime}`);
  return at;
}

/**
 * 瀏覽器的時鐘固定在這個時間點（帶時區的 ISO 8601），畫面上就不會出現執行當下的時間。在 page.goto 之前呼叫。
 * Date.now() 不會前進，所以靠它判斷時間到了沒的程式（rxjs 的 debounceTime、throttleTime）永遠不會觸發；
 * 那樣的頁面用 startBrowserClock()。
 */
export async function fixBrowserClock(page: Page, isoTime: string): Promise<void> {
  await page.clock.setFixedTime(instant(isoTime));
}

/** 瀏覽器的時鐘從這個時間點開始照常前進。日期與分鐘在一次執行內不會跨過去的頁面用它。在 page.goto 之前呼叫。 */
export async function startBrowserClock(page: Page, isoTime: string): Promise<void> {
  await page.clock.install({ time: instant(isoTime) });
}

/** 手冊的一張圖：<編號> 要與 manual/<功能>.md 引用的示意圖相同（harness-core/manual check 檢查）。 */
export async function shot(page: Page, id: string, highlight?: Locator, clip?: Locator): Promise<void> {
  if (!ID.test(id)) throw new Error(`圖的編號只能用小寫英文、數字與 -：${id}`);
  await page.evaluate(() => document.fonts.ready);
  if (highlight) {
    await highlight.evaluate((el: HTMLElement) => { el.style.outline = '3px solid #e8590c'; el.style.outlineOffset = '2px'; });
  }
  const file = path.join(shotsDir(), `${id}.png`);
  if (clip) await clip.screenshot({ path: file, animations: 'disabled', style: SCREENSHOT_STYLE });
  else await page.screenshot({ path: file, animations: 'disabled', style: SCREENSHOT_STYLE });
  if (highlight) {
    await highlight.evaluate((el: HTMLElement) => { el.style.outline = ''; el.style.outlineOffset = ''; });
  }
}
