// Drives the demo as a customer and as support agents, and saves the screenshots.
// Usage: node shots.mjs <app-url> <out-dir>
import { chromium } from 'playwright';

const [base, out] = process.argv.slice(2);
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 920 }, deviceScaleFactor: 2 });
const errors = [];
page.on('pageerror', (e) => errors.push(e.message));
const shot = (name, opts = {}) => page.screenshot({ path: `${out}/${name}.png`, ...opts });
const signIn = async (name) => {
  await page.goto(new URL('login/', base).href);
  await page.getByRole('button', { name: new RegExp(name) }).click();
};

await page.goto(new URL('login/', base).href);
await shot('sign-in');

// Sam, an agent: the dashboard, the queue that needs attention, a ticket, the reports.
await signIn('Sam Okafor');
await page.getByRole('heading', { name: /Good to see you, Sam/ }).waitFor();
await shot('dashboard');
await page.getByRole('link', { name: /Needs attention/ }).first().click();
await page.getByRole('heading', { name: 'Needs attention', exact: true }).waitFor();
await shot('queue');
await page.goto(new URL('tickets/?view=all&q=Maria', base).href);
await page.getByRole('link', { name: /Notes not syncing between devices/ }).first().click();
await page.locator('.msgbox.note').first().waitFor();
await page.locator('#macro').selectOption({ label: 'Ask for more details' });
await shot('ticket');
await page.goto(new URL('reports/', base).href);
await page.getByRole('heading', { name: 'Reports' }).waitFor();
await shot('reports', { fullPage: true });
await page.getByRole('button', { name: 'Sign out' }).click();

// Maria, a customer: her tickets, a rating, help while writing a new ticket.
await signIn('Maria Lopez');
await page.getByRole('heading', { name: /how can we help/ }).waitFor();
await shot('customer');
await page.getByRole('link', { name: 'Rate the answer' }).first().click();
await page.getByRole('heading', { name: 'How did we do?' }).waitFor();
await shot('rating');
await page.goto(new URL('tickets/new/', base).href);
await page.getByLabel('Subject').fill('My notes stopped syncing to my phone');
await page.locator('#suggestions a').first().waitFor();
await shot('new-ticket');
await page.goto(new URL('help/', base).href);
await shot('help');

await browser.close();
if (errors.length) {
  console.error(errors.join('\n'));
  process.exit(1);
}
