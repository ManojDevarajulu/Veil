import { test } from "node:test";
import assert from "node:assert/strict";
import { segments, selectionRange, sliceCodePoints, toCodePoints, utf16ToCodePoint } from "./offsets.ts";

const text = "🙂 Seen Mary 🩺 today";

test("slices by code point after an emoji", () => {
  assert.equal(sliceCodePoints(toCodePoints(text), { start: 7, end: 11 }), "Mary");
});

test("maps a UTF-16 selection back to code points", () => {
  const chars = toCodePoints(text);
  const at = text.indexOf("today");
  const range = selectionRange(chars, at - 1, at + 5)!;
  assert.equal(sliceCodePoints(chars, range), "today");
  assert.deepEqual(range, { start: 14, end: 19 });
});

test("rounds a half-selected emoji outward", () => {
  const chars = toCodePoints("a🙂b");
  assert.equal(utf16ToCodePoint(chars, 2), 1);
  assert.equal(utf16ToCodePoint(chars, 2, true), 2);
  assert.equal(selectionRange(chars, 4, 4), null);
});

test("a marked span absorbs the findings it overlaps", () => {
  const f = { id: "2-6", start: 2, end: 6, category: "NAME", needs_review: true, reason: "" };
  const [only, ...others] = segments([f], [{ start: 4, end: 9, category: "OTHER_ID" }]);
  assert.equal(others.length, 0);
  assert.deepEqual([only.start, only.end, only.ids, only.addedIndex], [2, 9, ["2-6"], 0]);
});
