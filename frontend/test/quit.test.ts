import assert from "node:assert/strict";
import { test } from "node:test";
import { quitUrl } from "../src/lib/quit";

const search = (url: string) => `?quit=${encodeURIComponent(url)}`;

test("only the launcher's quit page is taken from the address", () => {
  const url = "http://127.0.0.1:5000/#quit=a_B-9";
  assert.equal(quitUrl(search(url)), url);
  assert.equal(quitUrl(""), null, "the editor opened without the launcher");
  for (const other of [
    "https://evil.example/",
    "javascript:alert(1)",
    "http://127.0.0.1:5000/",
    "http://127.0.0.1.evil.example:5000/#quit=x",
    "http://127.0.0.1:5000@evil.example/#quit=x",
    "http://127.0.0.1:5000/#quit=x y",
  ]) assert.equal(quitUrl(search(other)), null, other);
});
