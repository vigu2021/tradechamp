import { afterEach, describe, expect, it } from "vitest";

import { findShortcut, SHORTCUTS } from "@/features/chart/shortcuts";

afterEach(() => document.body.replaceChildren());

it.each([
  ["1", "1m candles"],
  ["6", "1d candles"],
  ["/", "Choose a coin"],
  ["g", "Go to a date"],
  ["G", "Go to a date"],
  ["r", "Reset chart"],
  ["End", "Newest candle"],
  ["ArrowLeft", "Older candles"],
  ["ArrowRight", "Newer candles"],
  ["+", "Zoom in"],
  ["=", "Zoom in"],
  ["-", "Zoom out"],
  ["?", "Keyboard shortcuts"],
  ["7", undefined],
  ["Tab", undefined],
])("the key %s is for: %s", (key, name) => {
  expect(nameOfShortcut({ key })).toBe(name);
});

it("takes a key typed with Shift, as some keyboards need for / and the digits", () => {
  expect(nameOfShortcut({ key: "/", shiftKey: true })).toBe("Choose a coin");
});

it.each([
  "ctrlKey",
  "altKey",
  "metaKey",
])("leaves a key with %s to the browser", (modifier) => {
  expect(nameOfShortcut({ key: "r", [modifier]: true })).toBeUndefined();
});

it.each([
  "input",
  "textarea",
  "select",
  "dialog",
])("leaves a key pressed in a %s alone", (tagName) => {
  const element = document.createElement(tagName);
  const inside = tagName === "dialog" ? document.createElement("p") : element;
  element.append(...(inside === element ? [] : [inside]));
  document.body.append(element);

  expect(nameOfShortcut({ key: "r" }, inside)).toBeUndefined();
});

describe("the list", () => {
  it("has every key once", () => {
    const keys = SHORTCUTS.flatMap((shortcut) => shortcut.keys);

    expect(new Set(keys).size).toBe(keys.length);
  });
});

function nameOfShortcut(
  init: KeyboardEventInit,
  target: Element = document.body,
): string | undefined {
  let name: string | undefined;
  const listener = (event: KeyboardEvent) => {
    name = findShortcut(event)?.name;
  };
  window.addEventListener("keydown", listener, { once: true });
  target.dispatchEvent(
    new KeyboardEvent("keydown", { ...init, bubbles: true }),
  );
  return name;
}
