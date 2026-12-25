// A cart's wasm module under node (V8, a browser's engine), over a stand-in
// for the verbs it imports, its files served from a folder: the frames run,
// their median and worst time, and the last frame as build/node_frame.raw
// (320x240 RGB565, little-endian).
//
//     node experiments/retro_go/node_host.mjs retro_go.moy/gbc.wasm FOLDER [FRAMES]
//         [--hz 60|30] [--players 2] [--script SEED] [--clock SEED] [--digests]
//
// The lockstep's check (lockstep_check.py): --hz steps each update by a
// match's tick, --players answers players(), --script holds buttons for
// both players drawn from SEED, --clock makes the cart's clock jump by
// random amounts (another console's), and --digests prints each update's
// shown frame's SHA-256 prefix, and what the module told its console of its
// emulator's state (moybyte_match_digest).
import crypto from 'crypto';
import fs from 'fs';

const args = process.argv.slice(2);
const opt = (name, dflt) => {
  const i = args.indexOf(name);
  return i < 0 ? dflt : (args[i + 1] === undefined || args[i + 1].startsWith('--') ? true : args[i + 1]);
};
const [wasmPath, dir] = args;
const frames = +(args[2] && !args[2].startsWith('--') ? args[2] : 60);
const hz = +opt('--hz', 60), players = +opt('--players', 1), digests = opt('--digests', false);

// A seeded stream (mulberry32), so a script and a clock are the same each run.
const stream = (seed) => () => {
  seed = (seed + 0x6D2B79F5) | 0;
  let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
const script = opt('--script', null) === null ? null : stream(+opt('--script'));
const clock = opt('--clock', null) === null ? null : stream(+opt('--clock'));
let held = [0, 0], cartMs = 0;

let mem, blits = 0, snd = 0, t0 = Date.now(), quit = false, pmem = new Int32Array(256);
const str = (p, n) => Buffer.from(mem.buffer, p, n).toString();
const imports = { moy: {
  btn: (b, p) => (held[p] >> b) & 1, key: () => 0, cls: () => 0, print: () => 0,
  rect: () => 0, cfg: () => -1, write: () => -3,
  players: () => players,
  time: () => clock ? cartMs : Date.now() - t0,
  pmem: (slot, v, write) => { if (write) pmem[slot] = v; return pmem[slot]; },
  snd: (p, n) => { snd += n; return n; },
  blit565: (p) => { blits++; lastFrame = Buffer.from(mem.buffer, p, 320*240*2); },
  quit: () => { quit = true; throw new Error('quit'); },
  read: (np, nn, off, dst, len) => {
    const f = dir + '/' + str(np, nn);
    if (!fs.existsSync(f)) return 0;
    const b = fs.readFileSync(f);
    if (len === 0) return Math.max(0, b.length - off);
    const k = Math.max(0, Math.min(len, b.length - off));
    b.copy(Buffer.from(mem.buffer, dst, k), 0, off, off + k);
    return k;
  },
  list: (pp, pn, index, dst, cap) => {
    const prefix = str(pp, pn);
    const names = fs.readdirSync(dir).filter((n) => n.startsWith(prefix)).sort();
    if (index >= names.length) return -1;
    const b = Buffer.from(names[index]);
    b.copy(Buffer.from(mem.buffer, dst, cap), 0, 0, Math.min(cap, b.length));
    return b.length;
  },
}, 'moybyte.app': { moybyte_lobby: () => 0, moybyte_log: () => 0,
  moybyte_match_digest: (ticks, d) => {
    if (digests) console.log('told ' + ticks + ' ' + (d >>> 0).toString(16).padStart(8, '0'));
    return 1;
  },
  moybyte_menuitem: () => 0, moybyte_on: () => 0, moybyte_recv: () => 0 }};
let lastFrame = null;
const { instance } = await WebAssembly.instantiate(fs.readFileSync(wasmPath), imports);
const ex = instance.exports; mem = ex.memory;
ex._initialize && ex._initialize();
ex._init();
const times = [];
for (let i = 0; i < frames && !quit; i++) {
  if (script && script() < 0.1) {
    held = [0, 1].map(() => Math.floor(script() * 256) & Math.floor(script() * 256));
  }
  if (clock) cartMs += Math.floor(clock() * 200);
  const a = performance.now();
  ex._update(1 / hz); ex._draw();
  times.push(performance.now() - a);
  if (digests && lastFrame) {
    console.log('frame ' + i + ' ' + crypto.createHash('sha256').update(lastFrame).digest('hex').slice(0, 16));
  }
}
times.sort((a, b) => a - b);
console.log(`frames ${times.length} blits ${blits} snd ${snd} median ${times[times.length >> 1].toFixed(2)} ms max ${times[times.length - 1].toFixed(1)} ms`);
if (!digests && lastFrame) fs.writeFileSync('build/node_frame.raw', lastFrame);
