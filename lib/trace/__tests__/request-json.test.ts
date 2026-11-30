import test from "node:test";
import assert from "node:assert/strict";
import { readBoundedJsonObject } from "../../server/request-json";

function request(body: BodyInit, headers?: HeadersInit): Request {
  return new Request("https://trace.example/api", {
    method: "POST",
    headers,
    body,
  });
}

test("bounded JSON reader parses objects and refuses oversized request bodies", async () => {
  const valid = await readBoundedJsonObject(request('{"text":"A short claim","consent":true}'), 128);
  assert.deepEqual(valid, { ok: true, value: { text: "A short claim", consent: true } });

  const tooLarge = await readBoundedJsonObject(request(`{"text":"${"a".repeat(256)}"}`), 64);
  assert.deepEqual(tooLarge, { ok: false, status: 413, message: "Request body is too large." });
});

test("bounded JSON reader rejects malformed JSON and non-object payloads", async () => {
  const malformed = await readBoundedJsonObject(request("{invalid json}"), 128);
  assert.equal(malformed.ok, false);
  if (!malformed.ok) assert.equal(malformed.status, 400);

  const scalar = await readBoundedJsonObject(request("null"), 128);
  assert.deepEqual(scalar, { ok: false, status: 400, message: "A JSON object is required." });

  const array = await readBoundedJsonObject(request("[]"), 128);
  assert.deepEqual(array, { ok: false, status: 400, message: "A JSON object is required." });
});

test("bounded JSON reader rejects invalid or over-limit Content-Length headers early", async () => {
  const declaredLarge = await readBoundedJsonObject(request("{}", { "content-length": "1024" }), 128);
  assert.deepEqual(declaredLarge, { ok: false, status: 413, message: "Request body is too large." });

  const invalidLength = await readBoundedJsonObject(request("{}", { "content-length": "not-a-length" }), 128);
  assert.deepEqual(invalidLength, { ok: false, status: 400, message: "Invalid request length." });
});
