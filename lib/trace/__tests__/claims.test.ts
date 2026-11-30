import test from "node:test";
import assert from "node:assert/strict";
import { extractClaimCandidates, toClaimDrafts } from "../claims";

test("claim extraction splits sentences and bullets without adding text", () => {
  const input = "The city posted a notice.\n- Service begins on Friday.\n2) The notice lists three districts.";
  assert.deepEqual(extractClaimCandidates(input), [
    "The city posted a notice.",
    "Service begins on Friday.",
    "The notice lists three districts.",
  ]);
});

test("claim extraction removes case-insensitive duplicates and respects the cap", () => {
  assert.deepEqual(extractClaimCandidates("One claim.\none claim.\nTwo claims.\nThree claims.", 2), [
    "One claim.",
    "Two claims.",
  ]);
  assert.deepEqual(extractClaimCandidates("  \n  "), []);
});

test("claim drafts remain open and unassessed", () => {
  const claims = toClaimDrafts(["A specific statement."]);
  assert.equal(claims.length, 1);
  assert.equal(claims[0]?.text, "A specific statement.");
  assert.equal(claims[0]?.assessment, "not_assessed");
  assert.equal(claims[0]?.explanation, "");
  assert.ok(claims[0]?.id);
});
