import assert from "node:assert/strict";
import { test } from "node:test";
import { buildReversible, restoreReply } from "./reidentify.ts";

test("buildReversible and restoreReply round-trip exactly", () => {
  const text = "Patient Alice Carter called 555-010-9999. Follow up with Alice Carter.";
  const findings = [
    { id: "f1", start: 8, end: 20, category: "NAME", needs_review: false, reason: "rule" },
    { id: "f2", start: 28, end: 40, category: "PHONE", needs_review: false, reason: "rule" },
    { id: "f3", start: 57, end: 69, category: "NAME", needs_review: false, reason: "rule" },
  ];
  const { redacted, tokenMap } = buildReversible(text, findings);
  assert.equal(redacted, "Patient [NAME_1] called [PHONE_1]. Follow up with [NAME_1].");
  assert.deepEqual(tokenMap, { "[NAME_1]": "Alice Carter", "[PHONE_1]": "555-010-9999" });

  const { restored, replacedCount } = restoreReply(redacted, tokenMap);
  assert.equal(restored, text);
  assert.equal(replacedCount, 3);
});

test("restoreReply does not collide on [NAME_1] vs [NAME_10]", () => {
  const tokenMap: Record<string, string> = {};
  for (let i = 1; i <= 11; i++) tokenMap[`[NAME_${i}]`] = `Person ${i}`;
  const { restored, replacedCount } = restoreReply("[NAME_1], [NAME_10], [NAME_11]", tokenMap);
  assert.equal(restored, "Person 1, Person 10, Person 11");
  assert.equal(replacedCount, 3);
});

test("restoreReply handles empty inputs cleanly", () => {
  assert.deepEqual(restoreReply("", { "[NAME_1]": "Alice" }), { restored: "", replacedCount: 0 });
  assert.deepEqual(restoreReply("hello [NAME_1]", {}), { restored: "hello [NAME_1]", replacedCount: 0 });
});
