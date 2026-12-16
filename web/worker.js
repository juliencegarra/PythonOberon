// Web worker: runs the Python RISC-5 emulator under Pyodide.
//
// Messages in : {type:'init'} {type:'mouse',x,y,buttons} {type:'key',key,ctrl}
//               {type:'paste',text} {type:'reset'} {type:'download'}
//               {type:'loadDisk', data} {type:'clearSaved'}
// Messages out: {type:'status',text} {type:'fb',y1,y2,data} {type:'stats',...}
//               {type:'disk',data} {type:'ready'} {type:'error',text}

const PYODIDE_URL = 'https://cdn.jsdelivr.net/pyodide/v0.27.2/full/';
const PY_FILES = ['__init__.py', 'bootrom.py', 'fp.py', 'disk.py', 'risc.py', 'keyboard.py', 'web.py'];
const DB_NAME = 'python-oberon';
const DB_STORE = 'sectors';

let pyodide = null;
let emu = null;
let running = false;
let db = null;

function status(text) { postMessage({ type: 'status', text }); }

// ---------------------------------------------------------------------------
// IndexedDB persistence of written disk sectors

function openDB() {
  return new Promise((resolve) => {
    try {
      const req = indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = () => req.result.createObjectStore(DB_STORE);
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
    } catch (e) { resolve(null); }
  });
}

function dbGetAll() {
  return new Promise((resolve) => {
    if (!db) return resolve([]);
    const out = [];
    const tx = db.transaction(DB_STORE, 'readonly');
    const cur = tx.objectStore(DB_STORE).openCursor();
    cur.onsuccess = () => {
      const c = cur.result;
      if (c) { out.push([c.key, c.value]); c.continue(); } else resolve(out);
    };
    cur.onerror = () => resolve(out);
  });
}

function dbPutPacked(packed) {
  if (!db || packed.length === 0) return;
  const tx = db.transaction(DB_STORE, 'readwrite');
  const st = tx.objectStore(DB_STORE);
  const dv = new DataView(packed.buffer, packed.byteOffset, packed.byteLength);
  for (let i = 0; i + 516 <= packed.length; i += 516) {
    const n = dv.getUint32(i, true);
    st.put(packed.slice(i + 4, i + 516), n);
  }
}

function dbClear() {
  return new Promise((resolve) => {
    if (!db) return resolve();
    const tx = db.transaction(DB_STORE, 'readwrite');
    tx.objectStore(DB_STORE).clear();
    tx.oncomplete = () => resolve();
    tx.onerror = () => resolve();
  });
}

// ---------------------------------------------------------------------------

async function init(base) {
  status('Loading Pyodide…');
  importScripts(PYODIDE_URL + 'pyodide.js');
  pyodide = await loadPyodide({ indexURL: PYODIDE_URL });

  status('Loading emulator sources…');
  pyodide.FS.mkdirTree('/app/oberon');
  for (const f of PY_FILES) {
    const r = await fetch(base + 'oberon/' + f);
    if (!r.ok) throw new Error('cannot fetch oberon/' + f);
    pyodide.FS.writeFile('/app/oberon/' + f, await r.text());
  }

  status('Loading disk image…');
  const r = await fetch(base + 'disk/Oberon.dsk');
  if (!r.ok) throw new Error('cannot fetch disk/Oberon.dsk');
  pyodide.FS.writeFile('/app/Oberon.dsk', new Uint8Array(await r.arrayBuffer()));

  db = await openDB();
  const saved = await dbGetAll();
  const packed = new Uint8Array(saved.length * 516);
  const dv = new DataView(packed.buffer);
  saved.forEach(([n, data], i) => {
    dv.setUint32(i * 516, n, true);
    packed.set(new Uint8Array(data), i * 516 + 4);
  });
  pyodide.FS.writeFile('/app/overlay.bin', packed);

  status('Starting machine…');
  pyodide.runPython(`
import sys
sys.path.insert(0, '/app')
from oberon.web import Emulator
with open('/app/Oberon.dsk', 'rb') as f: _img = f.read()
with open('/app/overlay.bin', 'rb') as f: _ovl = f.read()
emu = Emulator(_img, _ovl)
del _img, _ovl
`);
  emu = pyodide.globals.get('emu');
  status(saved.length ? `Booting (${saved.length} saved sectors restored)…` : 'Booting…');
  postMessage({ type: 'ready' });
  running = true;
  setTimeout(tick, 0);
  setInterval(flushDisk, 2000);
}

function sendDamage() {
  const d = emu.damage();
  if (d === undefined || d === null) return;
  const [y1, y2, bytes] = d.toJs();
  d.destroy();
  const data = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  postMessage({ type: 'fb', y1, y2, data }, [data.buffer]);
}

let lastStats = 0;
function tick() {
  if (!running) return;
  const t0 = performance.now();
  try {
    emu.frame(14);
    sendDamage();
  } catch (e) {
    running = false;
    postMessage({ type: 'error', text: String(e) });
    return;
  }
  const now = performance.now();
  if (now - lastStats > 1000) {
    lastStats = now;
    postMessage({ type: 'stats', text: emu.status() });
  }
  setTimeout(tick, Math.max(0, 16 - (now - t0)));
}

function flushDisk() {
  if (!emu) return;
  const p = emu.take_dirty_sectors();
  const packed = p.toJs ? p.toJs() : p;
  if (p.destroy) p.destroy();
  if (packed.length) dbPutPacked(packed);
}

onmessage = async (ev) => {
  const m = ev.data;
  try {
    switch (m.type) {
      case 'init':
        await init(m.base);
        break;
      case 'mouse':
        if (emu) emu.mouse(m.x, m.y, m.buttons);
        break;
      case 'key':
        if (emu) emu.key(m.key, m.ctrl);
        break;
      case 'paste':
        if (emu) emu.paste(m.text);
        break;
      case 'reset':
        if (emu) emu.reset();
        break;
      case 'download': {
        if (!emu) break;
        const p = emu.disk_image();
        const data = p.toJs();
        p.destroy();
        postMessage({ type: 'disk', data }, [data.buffer]);
        break;
      }
      case 'clearSaved':
        await dbClear();
        status('Saved changes cleared; reload the page to start from the original disk.');
        break;
    }
  } catch (e) {
    postMessage({ type: 'error', text: String(e && e.stack || e) });
  }
};
