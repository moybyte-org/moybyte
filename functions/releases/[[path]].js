// os.moybyte.com/releases/<channel>/<file>: the firmware releases, read out
// of the R2 bucket bound as RELEASES (wrangler.toml) under the same key,
// `<channel>/<file>` (tools/release_store.py publishes them). GET and HEAD
// only; a Range answers 206, a matching If-None-Match 304, and every answer
// carries Access-Control-Allow-Origin: * and the object's ETag, so a page on
// any origin reads it as the site's static files are read. no-cache: a
// release replaces a file under its name, so a cache revalidates each read.
const TYPES = {
  json: "application/json", bin: "application/octet-stream", zip: "application/zip",
  png: "image/png", md: "text/markdown; charset=utf-8", txt: "text/plain; charset=utf-8",
};

function headers(key, obj) {
  const h = new Headers({
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Expose-Headers": "Content-Length, Content-Range, ETag",
    "Accept-Ranges": "bytes",
    "Cache-Control": "no-cache",
    "Content-Type": TYPES[key.split(".").pop()] || "application/octet-stream",
  });
  if (obj) {
    h.set("ETag", obj.httpEtag);
    h.set("Last-Modified", obj.uploaded.toUTCString());
  }
  return h;
}

export async function onRequest({ request, env, params }) {
  const key = [].concat(params.path || []).join("/");
  if (request.method === "OPTIONS") {
    const h = headers(key);
    h.set("Access-Control-Allow-Headers", "Range, If-None-Match");
    return new Response(null, { status: 204, headers: h });
  }
  if (request.method !== "GET" && request.method !== "HEAD") {
    return new Response(null, { status: 405, headers: { Allow: "GET, HEAD, OPTIONS" } });
  }
  const head = await env.RELEASES.head(key);
  if (!head) return new Response("not found\n", { status: 404, headers: headers(key) });
  const h = headers(key, head);
  if (request.headers.get("If-None-Match") === head.httpEtag) {
    return new Response(null, { status: 304, headers: h });
  }
  if (request.method === "HEAD") {
    h.set("Content-Length", String(head.size));
    return new Response(null, { headers: h });
  }
  const range = byteRange(request.headers.get("Range"), head.size);
  if (range === null) {
    h.set("Content-Range", "bytes */" + head.size);
    return new Response(null, { status: 416, headers: h });
  }
  const obj = await env.RELEASES.get(key, range ? { range } : {});
  if (!obj) return new Response("not found\n", { status: 404, headers: headers(key) });
  if (!range) return new Response(obj.body, { headers: h });
  const last = range.offset + range.length - 1;
  h.set("Content-Range", "bytes " + range.offset + "-" + last + "/" + head.size);
  return new Response(obj.body, { status: 206, headers: h });
}

// A Range header's one byte range over `size` bytes: {offset, length},
// undefined for none (or one this answers whole: several ranges, another
// unit), null for one that does not overlap the object.
function byteRange(value, size) {
  const m = /^bytes=(\d*)-(\d*)$/.exec((value || "").trim());
  if (!m || (m[1] === "" && m[2] === "")) return undefined;
  let start, end;
  if (m[1] === "") {
    start = Math.max(0, size - Number(m[2]));
    end = size - 1;
  } else {
    start = Number(m[1]);
    end = m[2] === "" ? size - 1 : Math.min(Number(m[2]), size - 1);
  }
  if (start >= size || end < start) return null;
  return { offset: start, length: end - start + 1 };
}
