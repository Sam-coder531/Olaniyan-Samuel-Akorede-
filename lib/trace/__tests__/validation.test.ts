import test from "node:test";
import assert from "node:assert/strict";
import { MAX_UPLOAD_BYTES, validatePublicHttpsUrl, validateUploadSignature } from "../validation";

test("public HTTPS URL validation accepts ordinary secure public hostnames", () => {
  assert.deepEqual(validatePublicHttpsUrl("https://news.example.org/story?id=7"), { valid: true });
  assert.equal(validatePublicHttpsUrl("https://example.org:443/path").valid, true);
});

test("URL validation rejects insecure, credentialed, local, literal-IP and nonstandard-port URLs", () => {
  for (const url of [
    "http://example.org/",
    "https://user:pass@example.org/",
    "https://localhost/",
    "https://service.internal/",
    "https://127.0.0.1/",
    "https://2130706433/",
    "https://[::1]/",
    "https://example.org:8443/",
    "https://bad host.example/",
    "https://example.org/with spaces",
    "not a URL",
  ]) {
    assert.equal(validatePublicHttpsUrl(url).valid, false, url);
  }
});

test("upload signature validation accepts JPEG, PNG, WebP and PDF samples", () => {
  assert.equal(validateUploadSignature({ type: "image/jpeg", size: 3, name: "photo.jpg" }, new Uint8Array([255, 216, 255])).kind, "image");
  assert.equal(validateUploadSignature({ type: "image/png", size: 8, name: "photo.png" }, new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10])).kind, "image");
  assert.equal(validateUploadSignature({ type: "image/webp", size: 12, name: "photo.webp" }, new Uint8Array([82, 73, 70, 70, 0, 0, 0, 0, 87, 69, 66, 80])).kind, "image");
  assert.equal(validateUploadSignature({ type: "application/pdf", size: 5, name: "report.pdf" }, new Uint8Array([37, 80, 68, 70, 45])).kind, "document");
});

test("upload signature validation rejects spoofed MIME types, empty and oversized files", () => {
  assert.equal(validateUploadSignature({ type: "image/png", size: 8, name: "fake.png" }, new Uint8Array([0, 1, 2, 3, 4, 5, 6, 7])).valid, false);
  assert.equal(validateUploadSignature({ type: "image/png", size: 0, name: "empty.png" }, new Uint8Array()).valid, false);
  assert.equal(validateUploadSignature({ type: "application/pdf", size: MAX_UPLOAD_BYTES + 1, name: "large.pdf" }, new Uint8Array([37, 80, 68, 70, 45])).valid, false);
  assert.equal(validateUploadSignature({ type: "text/html", size: 8, name: "page.html" }, new Uint8Array([60, 104, 116, 109, 108, 62, 0, 0])).valid, false);
});
