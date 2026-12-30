// The window onto the app. The first pages come ready-made from first.json, so the desk shows at once;
// as soon as Python is up in the worker, every click and form goes to Django itself.
const $ = (id) => document.getElementById(id);
const frame = $('app');
const first = await fetch('py/first.json').then((r) => r.json());
const at = Date.parse(first.at);
const people = first.people;

let who = 'agent';
let ready = false;
let failed = false;
let turn = 0;

/* ---- Python ---- */
const worker = new Worker(new URL('worker.mjs', import.meta.url), { type: 'module' });
const waiting = new Map();
let seq = 0;
let up;
const started = new Promise((r) => { up = r; });
const state = (text, cls) => { $('state').querySelector('span').textContent = text; $('state').className = `state ${cls}`; };
worker.onerror = (e) => worker.onmessage({ data: { failed: e.message || 'the worker did not load' } });
worker.onmessage = ({ data }) => {
  if (data.step) { state(data.step, ''); $('step').textContent = data.step; }
  if (data.ready) { ready = true; state('Django is running here', 'on'); $('wait').hidden = true; up(); }
  if (data.failed) { failed = true; console.warn(data.failed); state('Reading only', 'off'); $('wait').hidden = true; up(); }
  if (data.id) { const w = waiting.get(data.id); waiting.delete(data.id); data.error ? w.no(new Error(data.error)) : w.ok(data.answer); }
};
worker.postMessage({ boot: { at, cookies: Object.fromEntries(Object.entries(people).map(([k, p]) => [k, p.cookies])) } });
const django = (method, url, body) => new Promise((ok, no) => { waiting.set(++seq, { ok, no }); worker.postMessage({ id: seq, who, method, url, body }); });

/* ---- pages ---- */
const base = new URL('./', location.href).href;
const early = (url) => people[who].pages[url]?.replace(/<!--same (\d+)-->/g, (_, i) => first.same[i]);
const FIT = '<style>.demo-banner{display:none!important}body.demo .side{top:0;height:100vh}@media(max-width:900px){body.demo .side{height:auto}}</style>';

function show(html, url, { push = true } = {}) {
  const doc = frame.contentDocument;
  doc.open();
  doc.write(html.replace('<head>', '<head><script>parent.deskHook(window)</script>').replace('</head>', `${FIT}</head>`).replaceAll('/static/fonts/', `${base}fonts/`));
  doc.close();
  document.title = doc.title || 'Helpdesk';
  const hash = `#${who}${url}`;
  if (push && location.hash !== hash) history.pushState(null, '', hash); else history.replaceState(null, '', hash);
  for (const b of document.querySelectorAll('[data-who]')) b.setAttribute('aria-pressed', String(b.dataset.who === who));
}

async function visit(url, { method = 'GET', body, push } = {}) {
  const mine = ++turn;
  if (!ready && method === 'GET') { const html = early(url); if (html) return show(html, url, { push }); }
  if (!ready && !failed) { $('wait').hidden = false; await started; }
  if (failed) return note('Python could not start in this browser, so this copy can only be read. The hosted server takes changes.');
  if (mine !== turn && method === 'GET') return undefined;
  frame.classList.add('busy');
  try {
    const a = await django(method, url, body);
    if (a.status >= 500) throw new Error(`${method} ${url}: ${a.status}`);
    if (mine === turn) show(a.body, a.url, { push });
  } catch (e) { note('Something went wrong with that click. Reload to start again.'); console.warn(e); } finally { frame.classList.remove('busy'); }
  return undefined;
}

function note(text) { $('wait').hidden = false; $('wait').classList.add('note'); $('wait').querySelector('b').textContent = text; $('step').textContent = ''; setTimeout(() => { $('wait').hidden = true; }, 6000); }

// The other person's view of the same ticket when they may see it; otherwise their own start page.
async function become(next) {
  if (next === who && ready === false) return visit('/');
  const url = new URL(location.href).hash.replace(/^#\w+/, '') || '/';
  who = next;
  const ticket = /^\/tickets\/\d+\/$/.test(url) ? url : null;
  if (!ticket) return visit('/');
  if (!ready) return visit(early(ticket) ? ticket : '/');
  const a = await django('GET', ticket);
  return a.status === 200 ? show(a.body, a.url) : visit('/');
}

/* ---- inside the app's own window: links, forms and its one fetch go to Django, not to the network ---- */
window.deskHook = (win) => {
  const path = (href) => { const u = new URL(href, 'https://helpdesk.example/'); return u.host === 'helpdesk.example' ? u.pathname + u.search : null; };
  win.HTMLFormElement.prototype.submit = win.HTMLFormElement.prototype.requestSubmit;
  win.fetch = async (href) => { if (!ready) await started; const a = await django('GET', path(href)); return new Response(a.body, { status: a.status }); };
  win.deskGo = (href) => visit(path(href));
  win.document.addEventListener('click', (e) => {
    const a = e.target.closest('a[href]');
    if (!a || e.defaultPrevented) return;
    const href = a.getAttribute('href');
    if (href.startsWith('#')) return;
    e.preventDefault();
    const to = path(href);
    if (to) visit(to); else window.open(a.href, '_blank', 'noopener');
  });
  win.document.addEventListener('submit', (e) => {
    if (e.defaultPrevented) return;
    e.preventDefault();
    const f = e.target;
    const data = new URLSearchParams(new win.FormData(f, e.submitter));
    const here = location.hash.replace(/^#\w+/, '') || '/';
    const to = path(new URL(f.getAttribute('action') || here, `https://helpdesk.example${here}`).href);
    const person = /^\/demo\/(\w+)\/$/.exec(to)?.[1];
    if (person) { who = person; }
    if (f.method === 'get') visit(`${to.split('?')[0]}?${data}`); else visit(to, { method: 'POST', body: data.toString() });
  });
};

/* ---- the bar ---- */
for (const b of document.querySelectorAll('[data-who]')) b.onclick = () => become(b.dataset.who);
$('try').onclick = (e) => { e.preventDefault(); who = 'agent'; visit(first.try); };
$('state').onclick = () => $('about').showModal();
$('about').onclick = (e) => { if (e.target === $('about')) $('about').close(); };
const open = (push) => {
  const [, w, url] = /^#(\w+)(\/.*)$/.exec(location.hash) ?? [null, 'agent', '/'];
  who = people[w] ? w : 'agent';
  visit(url, { push });
};
addEventListener('popstate', () => open(false));
open(false);
fetch('live.json').then((r) => (r.ok ? r.json() : null)).then((c) => { if (c?.url) $('live-link').href = c.url; }).catch(() => {});
