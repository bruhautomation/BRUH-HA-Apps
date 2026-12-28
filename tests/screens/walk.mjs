#!/usr/bin/env node
// The one screen check: start the real brAIn panel on a demo house, do the
// jobs a person does there, and look at every screen on a phone and a laptop.
//
//   node tests/screens/walk.mjs                 # about 40 seconds
//   node tests/screens/walk.mjs --only settings # the jobs whose name has it
//   node tests/screens/walk.mjs --shots DIR     # and keep a picture of each screen
//
// FEATURES.md beside this file says how a person reaches each feature and what
// proves it works. A new screen gets a line there and in SCREENS below; a new
// job a person does often gets one in JOBS. A job is a few presses and one
// proof that they worked, read back from the panel's own answer or after a
// reload, never from the look of the page.
//
// Chromium: Playwright's own, or CHROMIUM_PATH, or an installed Chrome.
import { spawn, execSync } from 'node:child_process';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..');
const flag = (name) => {
  const i = process.argv.indexOf(name);
  return i < 0 ? '' : process.argv[i + 1] || '';
};
const ONLY = flag('--only');
const SHOTS = flag('--shots');

function playwright() {
  const require = createRequire(import.meta.url);
  const places = [undefined, () => execSync('npm root -g').toString().trim()];
  for (const name of ['playwright', 'playwright-core']) {
    for (const place of places) {
      try {
        return require(place ? path.join(place(), name) : name);
      } catch { /* the next place */ }
    }
  }
  console.error('Playwright is not installed: npm install -g playwright-core');
  process.exit(2);
}

// Every screen of the panel, by the button that opens it.
const SCREENS = ['insights', 'findings', 'notes', 'archive', 'terminal', 'memory',
  'people', 'activity', 'housebook'];

const faults = [];
const open = async (page, view) => {
  for (const s of [`button.viewtab[data-view="${view}"]`, `#segNav button[data-view="${view}"]`]) {
    const b = page.locator(s).first();
    if (await b.count()) await b.evaluate((e) => e.click());
  }
};
const must = (ok, said) => { if (!ok) throw new Error(said); };
const api = (page, url) => page.evaluate(async (u) => (await fetch(u)).json(), url);
const until = async (said, ask, ms = 8000) => {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await ask()) return;
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error(said);
};
const waiting = async (page) => {
  const list = page.locator('#findList .btn-primary');
  await list.first().waitFor();
  return list.count();
};
const card = (page, words) => page.locator('#findList .btn-primary', { hasText: words }).first();
const undo = async (page) => {
  const b = page.locator('.toastundo').first();
  await b.waitFor();
  await b.click();
};

const JOBS = {
  'answer a card, and undo it': async (page) => {
    await open(page, 'findings');
    const before = await waiting(page);
    const todos = (await api(page, 'api/todo')).items?.length ?? 0;
    await card(page, 'Add to To Do').click();
    await until('the to-do list did not get the card',
      async () => ((await api(page, 'api/todo')).items?.length ?? 0) === todos + 1);
    await until('the card stayed on Needs you', async () => (await waiting(page)) === before - 1);
    await undo(page);
    await until('Undo did not take it off the to-do list',
      async () => ((await api(page, 'api/todo')).items?.length ?? 0) === todos);
    await until('Undo did not bring the card back', async () => (await waiting(page)) === before);
  },
  'answer a question brAIn asked': async (page) => {
    await open(page, 'findings');
    const before = await waiting(page);
    await card(page, 'Yes').click();
    await until('the question stayed', async () => (await waiting(page)) === before - 1);
    await page.reload();
    await open(page, 'findings');
    must((await waiting(page)) === before - 1, 'the question came back after a reload');
  },
  'ask a question in the chat': async (page) => {
    await open(page, 'terminal');
    await page.fill('#chatInput', 'How warm is the kitchen?');
    await page.click('#chatSend');
    await page.getByText('the kitchen is 21 °C').first().waitFor({ timeout: 15000 });
  },
  'change a setting, and find it kept': async (page) => {
    const at = async () => {
      await page.click('#settingsBtn');
      await page.locator('.setnavbtn[data-sec="permissions"]').click();
      const box = page.locator('#setTalkFirst');
      await box.waitFor({ state: 'attached' });
      return box;
    };
    const box = await at();
    const was = await box.isChecked();
    await Promise.all([
      page.waitForResponse((r) => r.url().includes('/api/settings') && r.request().method() === 'PUT'),
      box.evaluate((e) => e.click())]);
    await page.reload();
    must((await (await at()).isChecked()) !== was, 'the setting was not kept over a reload');
  },
  'open every section of settings': async (page) => {
    await page.click('#settingsBtn');
    const names = await page.locator('.setnavbtn:visible').evaluateAll(
      (all) => all.map((b) => b.dataset.sec));
    must(names.length > 8, `only ${names.length} settings sections`);
    for (const name of names) {
      await page.locator(`.setnavbtn[data-sec="${name}"]`).click();
      await page.waitForTimeout(120);
      await look(page, `settings-${name}`);
    }
  },
  'find a fact in memory': async (page) => {
    await open(page, 'memory');
    await page.fill('#kKnownSearch', 'bins');
    await until('the search did not narrow the list',
      async () => (await page.locator('.kfactopen:visible').count()) === 1);
    must((await page.locator('.kfactopen:visible').innerText()).includes('Bins go out'),
      'the wrong fact was found');
  },
};

JOBS['write the house pages, and keep a line of your own'] = async (page) => {
  await open(page, 'housebook');
  await page.getByRole('button', { name: 'Write the pages' }).click();
  await page.locator('.pagepick .pill', { hasText: 'Kitchen' }).click({ timeout: 15000 });
  must(!(await page.locator('#housePages').innerText()).includes('A line with no source'),
    'a line that cites nothing was kept');
  await look(page, 'house-page');
  await page.locator('#housePages .booksecadd').click();
  await page.fill('#pageAddText', 'The stopcock is under the sink.');
  await page.locator('#housePages .btn.primary', { hasText: 'Add' }).click();
  await page.getByText('The stopcock is under the sink.').waitFor();
  await page.reload();
  const mine = (await api(page, 'api/house_pages')).pages
    .flatMap((p) => p.lines).filter((l) => l.by === 'you');
  must(mine.length === 1, 'the line was not kept over a reload');
};

JOBS['sign in to Claude, from Ask, after a wrong code'] = async (page) => {
  await page.evaluate(() => fetch('api/auth/logout', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{"shared":true}' }));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await open(page, 'terminal');
  await page.locator('#askSignInGo').waitFor();
  must(!(await page.locator('#chatInput').isVisible()), 'a signed-out Ask still took messages');
  await look(page, 'ask-signed-out');
  await page.click('#askSignInGo');
  await look(page, 'sign-in');
  const paste = async (code) => {
    await page.click('#setupStart');
    await page.locator('#setupUrl').waitFor();
    must((await page.getAttribute('#setupUrl', 'href')).startsWith('https://claude.ai/oauth/authorize?'),
      'the link is not the sign-in page');
    await page.fill('#setupCode', code);
    await look(page, 'sign-in-link');
    await page.click('#setupSubmit');
  };
  await paste('wrong-code');
  await page.locator('#setupErr', { hasText: 'wasn\'t accepted' }).waitFor();
  await paste('good-code');
  await until('the sign-in did not finish', async () => (await api(page, 'api/auth')).authenticated);
  await open(page, 'terminal');
  await page.locator('#askSignInGo').waitFor({ state: 'hidden' });
};

// What is wrong with a screen whatever it shows: it scrolls sideways, or it
// is empty.
async function look(page, name) {
  const width = page.viewportSize().width;
  const got = await page.evaluate(() => {
    const wide = document.documentElement.scrollWidth - document.documentElement.clientWidth;
    // A closed picker is cut off by its own box, on purpose.
    const cut = (e) => { for (let p = e.parentElement; p; p = p.parentElement) if (getComputedStyle(p).overflowX !== 'visible' && p.getBoundingClientRect().right <= innerWidth) return true; return false; };
    const past = [...document.querySelectorAll('button, input, select, textarea')]
      .filter((e) => e.checkVisibility() && !cut(e))
      .filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.left >= 0 && r.right > innerWidth + 1; })
      .map((e) => e.id || e.className || e.tagName);
    return { wide, past: past.slice(0, 3), text: document.body.innerText.trim().length };
  });
  if (got.wide > 1) faults.push(`${name} at ${width}px scrolls sideways by ${got.wide}px`);
  if (got.past.length) faults.push(`${name} at ${width}px has a control past the edge: ${got.past.join(', ')}`);
  if (got.text < 40) faults.push(`${name} at ${width}px is empty`);
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${name}-${width}.png`) });
}

const freePort = () => new Promise((ok) => {
  const s = net.createServer();
  s.listen(0, '127.0.0.1', () => { const { port } = s.address(); s.close(() => ok(port)); });
});

async function startPanel() {
  const port = await freePort();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'brain-walk-'));
  const log = [];
  const proc = spawn('python3', [path.join(ROOT, 'tests/manual/demo_panel.py'), dir], {
    env: { ...process.env, DEMO_PORT: String(port), DEMO_AS_INGRESS: '1',
      BRAIN_CLAUDE_BIN: path.join(HERE, 'claude_standin.py'), BRAIN_CHAT_MEM_FLOOR_MB: '0' } });
  for (const s of [proc.stdout, proc.stderr]) s.on('data', (d) => log.push(String(d)));
  const url = `http://127.0.0.1:${port}/`;
  const gone = new Promise((ok) => proc.once('exit', ok));
  const stop = async () => {
    proc.kill();
    // The panel gets the ten seconds the Supervisor gives it.
    const slow = setTimeout(() => proc.kill('SIGKILL'), 10000);
    await gone;
    clearTimeout(slow);
    fs.rmSync(dir, { recursive: true, force: true, maxRetries: 5 });
  };
  for (let i = 0; i < 150; i += 1) {
    try {
      const ready = await fetch(`${url}api/ready`);
      if (ready.ok) return { url, log, stop };
    } catch { /* not listening yet */ }
    if (proc.exitCode !== null) break;
    await new Promise((r) => setTimeout(r, 200));
  }
  await stop();
  console.error(`the panel did not start:\n${log.join('').slice(-3000)}`);
  process.exit(1);
}

const { chromium } = playwright();
const launch = async () => {
  if (process.env.CHROMIUM_PATH) return chromium.launch({ executablePath: process.env.CHROMIUM_PATH });
  try { return await chromium.launch(); } catch { return chromium.launch({ channel: 'chrome' }); }
};

if (SHOTS) fs.mkdirSync(SHOTS, { recursive: true });
const [panel, browser] = await Promise.all([startPanel(), launch()]);
const pageAt = async (width, height, touch) => {
  const ctx = await browser.newContext({ viewport: { width, height }, hasTouch: touch, isMobile: touch });
  const page = await ctx.newPage();
  page.setDefaultTimeout(8000);
  page.on('pageerror', (e) => faults.push(`script error: ${e.message}`));
  page.on('response', (r) => {
    // 503 is the panel saying its house is not reachable, which here it is not.
    if (r.status() >= 500 && r.status() !== 503) faults.push(`${r.status()} from ${new URL(r.url()).pathname}`);
  });
  await page.goto(panel.url);
  await page.locator('button.viewtab:not([hidden])').first().waitFor();
  return page;
};

try {
  // One after another: they share one demo house.
  for (const [name, job] of Object.entries(JOBS)) {
    if (ONLY && !name.includes(ONLY)) continue;
    const started = Date.now();
    const before = faults.length;
    const page = await pageAt(1200, 900, false);
    try { await job(page); } catch (e) { faults.push(`${name}: ${e.message.split('\n')[0]}`); }
    await page.context().close();
    console.log(`${faults.length === before ? 'ok  ' : 'FAIL'} ${name} ${((Date.now() - started) / 1000).toFixed(1)}s`);
  }
  if (!ONLY) {
    const before = faults.length;
    const started = Date.now();
    await Promise.all([[390, 844, true], [1200, 900, false]].map(async (size) => {
      const page = await pageAt(...size);
      for (const view of SCREENS) {
        await open(page, view);
        await page.waitForTimeout(350);
        await look(page, view);
      }
      await page.context().close();
    }));
    console.log(`${faults.length === before ? 'ok  ' : 'FAIL'} every screen, phone and laptop ${((Date.now() - started) / 1000).toFixed(1)}s`);
  }
  const broke = panel.log.join('').match(/unhandled error in .*/g) || [];
  faults.push(...new Set(broke));
} finally {
  await browser.close();
  await panel.stop();
}
for (const f of [...new Set(faults)]) console.log(`  ${f}`);
process.exit(faults.length ? 1 : 0);
