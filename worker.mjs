// Python in the background of this tab: loads the interpreter, unpacks Django and this app, opens the
// SQLite file and answers the page's clicks one at a time.
import { loadPyodide } from './pyodide/pyodide.mjs';

const say = (step) => postMessage({ step });
let python;

async function boot({ at, cookies }) {
  // The tickets were made at one moment; Python's clock starts there, so "due in 35m" is still true.
  const RealDate = Date;
  const off = at - RealDate.now();
  globalThis.Date = class extends RealDate {
    constructor(...a) { if (a.length) super(...a); else super(RealDate.now() + off); }
    static now() { return RealDate.now() + off; }
  };
  say('Fetching Python');
  const get = (f) => fetch(new URL(`py/${f}`, import.meta.url)).then((r) => { if (!r.ok) throw new Error(`${f}: ${r.status}`); return r.arrayBuffer(); });
  const [py, app, db] = await Promise.all([loadPyodide({ indexURL: new URL('pyodide/', import.meta.url).href }), get('app.zip'), get('db.sqlite3')]);
  say('Starting Django');
  py.FS.mkdirTree('/desk');
  py.FS.writeFile('/desk/helpdesk.sqlite3', new Uint8Array(db));
  py.unpackArchive(app, 'zip', { extractDir: '/desk' });
  py.globals.set('cookies_json', JSON.stringify(cookies));
  py.runPython(`
import json, os, sys
sys.path.insert(0, "/desk")
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings_browser"
os.environ["SQLITE_PATH"] = "/desk/helpdesk.sqlite3"
import django
django.setup()
from desk import Desk
desk = Desk(json.loads(cookies_json))
assert desk.go("agent", "GET", "/")["status"] == 200
`);
  python = py.runPython('desk.go_json');
  postMessage({ ready: true });
}

onmessage = async ({ data }) => {
  if (data.boot) {
    try { await boot(data.boot); } catch (e) { postMessage({ failed: String(e) }); }
    return;
  }
  try { postMessage({ id: data.id, answer: JSON.parse(python(data.who, data.method, data.url, data.body ?? '')) }); }
  catch (e) { postMessage({ id: data.id, error: String(e) }); }
};
