// Drives the demo as a customer and as an agent, and saves the screenshots.
// Usage: node shots.mjs <app-url> <out-dir>
import { chromium } from 'playwright';

const [base, out] = process.argv.slice(2);
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 860 }, deviceScaleFactor: 2 });
const errors = [];
page.on('pageerror', (e) => errors.push(e.message));

await page.goto(new URL('login/', base).href);
await page.screenshot({ path: `${out}/sign-in.png` });

// Maria, a customer, sees only her own tickets.
await page.getByRole('button', { name: /Maria/ }).click();
await page.getByRole('heading', { name: 'My tickets' }).waitFor();
await page.screenshot({ path: `${out}/customer.png` });
await page.getByRole('button', { name: 'Sign out' }).click();

// Sam, an agent, sees every ticket and the internal notes.
await page.goto(new URL('login/', base).href);
await page.getByRole('button', { name: /Sam/ }).click();
await page.getByRole('heading', { name: 'All tickets' }).waitFor();
await page.screenshot({ path: `${out}/agent.png` });
await page.getByRole('link', { name: "Can't download last month's invoice" }).click();
await page.locator('.comment.note').first().waitFor();
await page.screenshot({ path: `${out}/ticket.png`, fullPage: true });

await browser.close();
if (errors.length) {
  console.error(errors.join('\n'));
  process.exit(1);
}
