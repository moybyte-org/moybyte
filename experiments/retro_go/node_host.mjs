// A cart's wasm module under node (V8, a browser's engine), over a stand-in
// for the verbs it imports, its files served from a folder: the frames run,
// their median and worst time, and the last frame as build/node_frame.raw
// (320x240 RGB565, little-endian).
//
//     node experiments/retro_go/node_host.mjs retro_go.moy/gbc.wasm FOLDER [FRAMES]
import fs from 'fs';
const [wasmPath, dir, frames] = [process.argv[2], process.argv[3], +process.argv[4] || 60];
let mem, blits = 0, snd = 0, t0 = Date.now(), quit = false;
const str = (p, n) => Buffer.from(mem.buffer, p, n).toString();
const imports = { moy: {
  btn: () => 0, key: () => 0, cls: () => 0, print: () => 0, time: () => Date.now() - t0,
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
}};
let lastFrame = null;
const { instance } = await WebAssembly.instantiate(fs.readFileSync(wasmPath), imports);
const ex = instance.exports; mem = ex.memory;
ex._initialize && ex._initialize();
ex._init();
const times = [];
for (let i = 0; i < frames && !quit; i++) {
  const a = performance.now();
  ex._update(1 / 60); ex._draw();
  times.push(performance.now() - a);
}
times.sort((a, b) => a - b);
console.log(`frames ${times.length} blits ${blits} snd ${snd} median ${times[times.length >> 1].toFixed(2)} ms max ${times[times.length - 1].toFixed(1)} ms`);
if (lastFrame) fs.writeFileSync('build/node_frame.raw', lastFrame);
