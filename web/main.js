// Main thread: display, mouse and keyboard. The emulator runs in worker.js.

const W = 1024, H = 768;
const WHITE = [0xfd, 0xf6, 0xe3], BLACK = [0x10, 0x12, 0x14];

const canvas = document.getElementById('screen');
const ctx = canvas.getContext('2d');
const img = ctx.createImageData(W, H);
const statusEl = document.getElementById('status');
const statsEl = document.getElementById('stats');

// Display size. Oberon's 1-bit fonts are only readable when each Oberon pixel maps to a
// whole number of *physical* screen pixels; any other scale drops or doubles pixel rows.
// So the CSS size is computed from devicePixelRatio (Windows display scaling, browser zoom).
const zoomSel = document.getElementById('zoom');
zoomSel.value = localStorage.getItem('oberon-zoom') || 'auto';
function layout() {
  const dpr = window.devicePixelRatio || 1;
  const mode = zoomSel.value;
  canvas.classList.toggle('smooth', mode === 'fit');
  if (mode === 'fit') {
    const availW = document.documentElement.clientWidth - 32;
    const availH = window.innerHeight - canvas.parentElement.getBoundingClientRect().top - 16;
    const s = Math.min(availW / W, availH / H);
    canvas.style.width = (W * s) + 'px';
    canvas.style.height = (H * s) + 'px';
    return;
  }
  let z;
  if (mode === 'auto') {
    const availDev = (document.documentElement.clientWidth - 32) * dpr;
    z = Math.max(1, Math.floor(availDev / W));
  } else {
    z = parseInt(mode, 10);
  }
  canvas.style.width = (W * z / dpr) + 'px';
  canvas.style.height = (H * z / dpr) + 'px';
}
zoomSel.addEventListener('change', () => {
  localStorage.setItem('oberon-zoom', zoomSel.value); layout(); canvas.focus();
});
window.addEventListener('resize', layout);
layout();

// Base URL of the repository root (web/ lives one level below it).
const base = new URL('../', location.href).href;
const worker = new Worker('worker.js');

// Pre-fill the screen
for (let i = 0; i < W * H; i++) {
  img.data[i * 4] = BLACK[0]; img.data[i * 4 + 1] = BLACK[1];
  img.data[i * 4 + 2] = BLACK[2]; img.data[i * 4 + 3] = 255;
}
ctx.putImageData(img, 0, 0);

// 32-bit pixel values for fast expansion
const px = new Uint32Array(img.data.buffer);
const le = new Uint8Array(new Uint32Array([1]).buffer)[0] === 1;
function rgba(c) {
  return le ? ((255 << 24) | (c[2] << 16) | (c[1] << 8) | c[0]) >>> 0
            : ((c[0] << 24) | (c[1] << 16) | (c[2] << 8) | 255) >>> 0;
}
const PW = rgba(WHITE), PB = rgba(BLACK);

function drawLines(y1, y2, bytes) {
  const words = new Uint32Array(bytes.buffer, bytes.byteOffset, bytes.byteLength >> 2);
  let wi = 0;
  for (let line = y1; line <= y2; line++) {
    const row = (H - 1 - line) * W;           // Oberon line 0 is at the bottom
    for (let col = 0; col < 32; col++) {
      let w = words[wi++];
      const o = row + col * 32;
      for (let b = 0; b < 32; b++) {
        px[o + b] = (w & 1) ? PW : PB;
        w >>>= 1;
      }
    }
  }
  const top = H - 1 - y2;
  ctx.putImageData(img, 0, 0, 0, top, W, y2 - y1 + 1);
}

worker.onmessage = (ev) => {
  const m = ev.data;
  switch (m.type) {
    case 'status': statusEl.textContent = m.text; break;
    case 'stats': statsEl.textContent = m.text; break;
    case 'ready': statusEl.textContent = 'Running'; canvas.focus(); break;
    case 'fb': drawLines(m.y1, m.y2, m.data); break;
    case 'error': statusEl.textContent = 'Error: ' + m.text; console.error(m.text); break;
    case 'disk': {
      const blob = new Blob([m.data], { type: 'application/octet-stream' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'Oberon.dsk';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
      break;
    }
  }
};
worker.postMessage({ type: 'init', base });

// ---------------------------------------------------------------------------
// Mouse

let mx = 0, my = 0;
let buttons = 0;          // bit0 left, bit1 middle, bit2 right (physical)
let altMiddle = false;    // Alt key held = middle button
let clickAsMiddle = false;

function sendMouse() {
  let b = buttons;
  if (altMiddle) b |= 2;
  if (clickAsMiddle && (b & 1)) b = (b & ~1) | 2;
  worker.postMessage({ type: 'mouse', x: mx, y: my, buttons: b });
}

function updatePos(e) {
  const r = canvas.getBoundingClientRect();
  mx = Math.max(0, Math.min(W - 1, Math.floor((e.clientX - r.left) * W / r.width)));
  my = Math.max(0, Math.min(H - 1, Math.floor((e.clientY - r.top) * H / r.height)));
}

const BTN = { 0: 1, 1: 2, 2: 4 };   // DOM button -> our bit
canvas.addEventListener('mousemove', (e) => { updatePos(e); sendMouse(); });
canvas.addEventListener('mousedown', (e) => {
  e.preventDefault();
  canvas.focus();
  updatePos(e);
  if (e.button === 0 && e.altKey) clickAsMiddle = true;
  buttons |= BTN[e.button] || 0;
  sendMouse();
});
window.addEventListener('mouseup', (e) => {
  buttons &= ~(BTN[e.button] || 0);
  sendMouse();
  if (!(buttons & 1)) clickAsMiddle = false;
});
canvas.addEventListener('contextmenu', (e) => e.preventDefault());
canvas.addEventListener('auxclick', (e) => e.preventDefault());

// ---------------------------------------------------------------------------
// Keyboard

canvas.addEventListener('keydown', (e) => {
  if (e.key === 'Alt') {
    e.preventDefault();
    if (!altMiddle) { altMiddle = true; sendMouse(); }
    return;
  }
  // Let the browser handle paste (we get a 'paste' event)
  if ((e.ctrlKey || e.metaKey) && (e.key === 'v' || e.key === 'V')) return;
  if (e.metaKey) return;
  if (e.key.length === 1 || ['Enter', 'Backspace', 'Tab', 'Escape', 'Delete', 'F1'].includes(e.key)) {
    e.preventDefault();
    worker.postMessage({ type: 'key', key: e.key, ctrl: e.ctrlKey && !e.altKey });
  }
});
canvas.addEventListener('keyup', (e) => {
  if (e.key === 'Alt') { e.preventDefault(); altMiddle = false; sendMouse(); }
});
canvas.addEventListener('blur', () => {
  if (altMiddle || buttons) { altMiddle = false; buttons = 0; sendMouse(); }
});
document.addEventListener('paste', (e) => {
  if (document.activeElement !== canvas) return;
  e.preventDefault();
  const text = (e.clipboardData || window.clipboardData).getData('text');
  if (text) worker.postMessage({ type: 'paste', text });
});

// ---------------------------------------------------------------------------
// Buttons

document.getElementById('btn-reset').onclick = () => { worker.postMessage({ type: 'reset' }); canvas.focus(); };
document.getElementById('btn-download').onclick = () => worker.postMessage({ type: 'download' });
document.getElementById('btn-clear').onclick = () => {
  if (confirm('Forget all disk changes saved in this browser? (Takes effect after reloading the page.)')) {
    worker.postMessage({ type: 'clearSaved' });
  }
};
