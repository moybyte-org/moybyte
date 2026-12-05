// boot_anim.js's frames for tests/test_web_boot_anim_js.py: reads a job
// (JSON on stdin: [{w, h, pal, t}, ...], `t` a frame's time in ms or, with
// `pm`, the splash with its bar at pm of 1000) and prints each frame's sha1
// on a line of its own, or with `raw` writes the frames to that file.
import { readFileSync, writeFileSync } from "node:fs";
import { createHash } from "node:crypto";
import vm from "node:vm";

vm.runInThisContext(readFileSync(new URL("./boot_anim.js", import.meta.url), "utf-8"));
const B = globalThis.MoyBoot;
const job = JSON.parse(readFileSync(0, "utf-8"));
const out = [], raw = [];
for (const j of job.frames) {
    const fb = new Uint16Array(j.w * j.h);
    if (j.pm !== undefined) {
        B.frame(fb, j.w, j.h, B.STILL, j.pal);
        B.bar(fb, j.w, j.h, j.pal, j.pm);
    } else {
        B.frame(fb, j.w, j.h, j.t, j.pal);
    }
    const bytes = new Uint8Array(fb.buffer);
    if (job.raw) raw.push(Buffer.from(bytes));
    else out.push(createHash("sha1").update(bytes).digest("hex"));
}
if (job.raw) writeFileSync(job.raw, Buffer.concat(raw));
else process.stdout.write(out.join("\n") + "\n");
