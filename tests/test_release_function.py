"""functions/releases/[[path]].js, the route os.moybyte.com serves the
releases' bucket through, run under node over a bucket in memory with R2's
binding shape (head, get with a range): what a device's updater and a page's
ranged read are answered."""

import json
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FUNCTION = os.path.join(ROOT, "functions", "releases", "[[path]].js")

RUN = r"""
import { pathToFileURL } from "node:url";
const { onRequest } = await import(pathToFileURL(process.argv[1]));
const body = new Uint8Array(100).map((_, i) => i);
const objects = { "firmware-beta/latest-tdeck.json": new TextEncoder().encode('{"v":1}'),
                  "firmware-beta/tdeck-moybyte_tdeck_app.bin": body };
const meta = (key) => ({ key, size: objects[key].length, httpEtag: '"e-' + key.length + '"',
                         uploaded: new Date(0) });
const env = { RELEASES: {
  async head(key) { return objects[key] ? meta(key) : null; },
  async get(key, opts) {
    if (!objects[key]) return null;
    const r = opts && opts.range;
    const bytes = r ? objects[key].slice(r.offset, r.offset + r.length) : objects[key];
    return Object.assign(meta(key), { body: bytes });
  },
} };
const out = [];
for (const [method, path, headers] of JSON.parse(process.argv[2])) {
  const request = new Request("https://os.moybyte.com/releases/" + path, { method, headers });
  const res = await onRequest({ request, env, params: { path: path.split("/") } });
  const got = res.body ? new Uint8Array(await res.arrayBuffer()) : new Uint8Array();
  out.push({ status: res.status, headers: Object.fromEntries(res.headers), body: Array.from(got) });
}
console.log(JSON.stringify(out));
"""

APP = "firmware-beta/tdeck-moybyte_tdeck_app.bin"
JSON_ = "firmware-beta/latest-tdeck.json"


def _ask(*requests):
    if shutil.which("node") is None:
        pytest.skip("no node")
    p = subprocess.run(["node", "--input-type=module", "-e", RUN, FUNCTION,
                        json.dumps([list(r) for r in requests])],
                       capture_output=True, text=True, check=True)
    return json.loads(p.stdout)


def test_a_file_is_served_whole_with_its_type_cors_and_etag():
    whole, manifest = _ask(("GET", APP, {}), ("GET", JSON_, {}))
    assert whole["status"] == 200 and whole["body"] == list(range(100))
    assert whole["headers"]["access-control-allow-origin"] == "*"
    assert whole["headers"]["content-type"] == "application/octet-stream"
    assert whole["headers"]["etag"].startswith('"')
    assert whole["headers"]["accept-ranges"] == "bytes"
    assert manifest["headers"]["content-type"] == "application/json"


def test_a_range_is_answered_206_and_one_past_the_end_416():
    mid, tail, open_, past, many = _ask(
        ("GET", APP, {"Range": "bytes=10-19"}), ("GET", APP, {"Range": "bytes=-5"}),
        ("GET", APP, {"Range": "bytes=95-"}), ("GET", APP, {"Range": "bytes=100-"}),
        ("GET", APP, {"Range": "bytes=0-1,5-6"}))
    assert (mid["status"], mid["body"]) == (206, list(range(10, 20)))
    assert mid["headers"]["content-range"] == "bytes 10-19/100"
    assert (tail["status"], tail["body"]) == (206, list(range(95, 100)))
    assert open_["headers"]["content-range"] == "bytes 95-99/100"
    assert past["status"] == 416 and past["headers"]["content-range"] == "bytes */100"
    assert many["status"] == 200 and len(many["body"]) == 100


def test_a_matching_etag_is_304_and_a_missing_file_404():
    first, = _ask(("GET", JSON_, {}))
    again, missing, head, post = _ask(
        ("GET", JSON_, {"If-None-Match": first["headers"]["etag"]}),
        ("GET", "firmware-beta/nope.json", {}), ("HEAD", APP, {}), ("POST", APP, {}))
    assert again["status"] == 304 and again["body"] == []
    assert missing["status"] == 404
    assert missing["headers"]["access-control-allow-origin"] == "*"
    assert head["status"] == 200 and head["headers"]["content-length"] == "100"
    assert post["status"] == 405
