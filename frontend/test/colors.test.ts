import assert from "node:assert/strict";
import { test } from "node:test";
import { hexOf, matching } from "../src/lib/colors";
import { catalog } from "./fixtures";

const colors = catalog.colors;

test("a colour value becomes a hex code: a name in any case, a hex code as it is, black for a name the list lacks", () => {
  assert.equal(hexOf(colors, "white"), "#ffffff");
  assert.equal(hexOf(colors, "WHITE"), "#ffffff");
  assert.equal(hexOf(colors, "#1a2b3c"), "#1a2b3c");
  assert.equal(hexOf(colors, "notacolour"), "#000000");
});

test("the search matches a part of the name, without case, and an empty one matches all", () => {
  assert.deepEqual(matching(colors, "blue").map((color) => color.name), colors.filter((color) => /blue/i.test(color.name)).map((color) => color.name));
  assert.deepEqual(matching(colors, " WHI ").map((color) => color.name), ["White"]);
  assert.equal(matching(colors, "").length, colors.length);
  assert.deepEqual(matching(colors, "zzz"), []);
});
