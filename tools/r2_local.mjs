// The local R2 bucket tools/release_store.py publishes into when it is given
// a state folder (--r2-local): wrangler's own simulation, the one
// `wrangler pages dev --persist-to DIR` serves functions/releases/ from, read
// and written through the binding wrangler.toml names (getPlatformProxy).
// Run under npx, which puts wrangler's node_modules/.bin on PATH:
//
//   npx -y -p wrangler@4.160.1 node tools/r2_local.mjs DIR list PREFIX
//   ... DIR get KEY FILE          exit 3 when there is no such object
//   ... DIR put KEY FILE [KEY FILE ...]
//   ... DIR delete KEY [KEY ...]
import { createRequire } from "node:module";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const bin = (process.env.PATH || "").split(":")
  .find((p) => p.endsWith("node_modules/.bin") && existsSync(join(p, "..", "wrangler", "package.json")));
if (!bin) {
  console.error("r2_local: no wrangler on PATH (run it under npx -p wrangler)");
  process.exit(2);
}
const req = createRequire(join(bin, "..", "wrangler", "package.json"));
const { getPlatformProxy } = await import(pathToFileURL(req.resolve("wrangler")));
const [dir, op, ...args] = process.argv.slice(2);
const config = join(dirname(dirname(fileURLToPath(import.meta.url))), "wrangler.toml");
const { env, dispose } = await getPlatformProxy({ configPath: config, persist: { path: join(dir, "v3") } });
const bucket = env.RELEASES;
let code = 0;
if (op === "list") {
  const out = [];
  let cursor;
  do {
    const got = await bucket.list({ prefix: args[0] || "", cursor });
    for (const o of got.objects) out.push({ key: o.key, size: o.size, last_modified: o.uploaded.toISOString() });
    cursor = got.truncated ? got.cursor : undefined;
  } while (cursor);
  process.stdout.write(JSON.stringify(out));
} else if (op === "get") {
  const obj = await bucket.get(args[0]);
  if (obj) writeFileSync(args[1], Buffer.from(await obj.arrayBuffer()));
  else code = 3;
} else if (op === "put") {
  for (let i = 0; i < args.length; i += 2) await bucket.put(args[i], readFileSync(args[i + 1]));
} else if (op === "delete") {
  for (const key of args) await bucket.delete(key);
} else {
  console.error("r2_local: list, get, put or delete");
  code = 2;
}
await dispose();
process.exit(code);
