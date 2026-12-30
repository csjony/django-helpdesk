// Opens the published page the way a visitor does and works a ticket from both sides, then takes the pictures.
// Usage: node desk.mjs <site-url> <out-dir>
import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import AxeBuilder from '@axe-core/playwright';

const [site, out] = process.argv.slice(2);
const browser = await chromium.launch();
const errors = [];
for (const [name, options] of [
  ['desk', { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 }],
  ['desk-phone', { viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true }],
]) {
  const page = await (await browser.newContext(options)).newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => ['error', 'warning'].includes(m.type()) && errors.push(m.text()));
  const app = page.frameLocator('#app');
  const shot = (what) => page.screenshot({ path: `${out}/${name}${what}.png` });
  const t = Date.now();
  await page.goto(site);
  await app.getByRole('heading', { name: 'Good to see you, Sam' }).waitFor();
  console.log(`${name}: the desk shows after ${Date.now() - t} ms`);
  await page.getByText('Django is running here').waitFor({ timeout: 60_000 });
  console.log(`${name}: Django runs after ${Date.now() - t} ms`);
  await page.waitForTimeout(300);
  await shot('');

  // Sam: a saved reply, an internal note, an answer.
  await page.locator('#try').click();
  await app.locator('#macro').selectOption({ label: 'Ask for more details' });
  await shot('-ticket');
  await app.getByRole('button', { name: 'Internal note' }).click();
  await app.locator('#body').fill('Token refreshed by hand on our side.');
  await app.locator('#send').click();
  await app.getByText('Note added.').waitFor();
  await app.locator('#body').fill('Your notes should be on both devices now, Maria.');
  await app.locator('#send').click();
  await app.getByText('Reply sent.').waitFor();

  // Maria: the answer is there, the note is not; a new ticket finds help while it is typed.
  await page.locator('[data-who=customer]').click();
  await app.getByRole('link', { name: 'New ticket' }).waitFor();
  await app.getByText('Your notes should be on both devices now, Maria.').waitFor();
  assert.equal(await app.getByText('Token refreshed by hand').count(), 0, 'an internal note reached a customer');
  await shot('-customer');
  await app.getByRole('link', { name: 'New ticket' }).click();
  await app.getByLabel('Subject').fill('My notes stopped syncing to my phone');
  await app.locator('#suggestions a').first().waitFor();
  await shot('-new');

  // Priya: search, a filter, reports.
  await page.locator('[data-who=lead]').click();
  await app.getByRole('heading', { name: 'Good to see you, Priya' }).waitFor();
  await app.getByRole('link', { name: /All open/ }).click();
  await app.getByLabel('Topic').selectOption({ label: 'Billing' });
  await page.waitForFunction(() => /category=\d+/.test(location.hash));
  await shot('-queue');
  await app.getByRole('link', { name: 'Reports' }).click();
  await app.getByRole('heading', { name: 'Reports', exact: true }).waitFor();
  await page.waitForTimeout(300);
  await shot('-reports');
  const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
  assert.deepEqual(violations.map((v) => `${v.id}: ${v.nodes[0].target}`), [], `axe on ${name}`);
  await page.goBack();
  await app.getByRole('heading', { name: 'All open' }).waitFor();
  console.log(`${name}: both sides of a ticket, search, reports and Back work; axe is clean`);
}
await browser.close();
assert.deepEqual(errors, [], 'browser errors');
