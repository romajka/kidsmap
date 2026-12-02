const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function boot({ fonts, measurementId = "" } = {}) {
  const classes = new Set();
  const timers = [];
  const dataLayer = [{ existing: true }];
  const window = { dataLayer, setTimeout: (callback, delay) => timers.push([callback, delay]) };
  const document = {
    currentScript: { dataset: { measurementId } },
    documentElement: { classList: { add: (name) => classes.add(name) } },
    fonts,
  };
  const source = fs.readFileSync(path.join(__dirname, "../../static/js/public_head.js"), "utf8");
  vm.runInNewContext(source, { document, window });
  return { window, dataLayer, classes, timers };
}

test("initializes the existing analytics queue and reveals icons after the font loads", async () => {
  let resolve;
  const font = new Promise((ready) => { resolve = ready; });
  const { classes, dataLayer, window } = boot({
    measurementId: "G-TEST123",
    fonts: {
      load: (family, glyph) => {
        assert.equal(family, '24px "Material Symbols Rounded"');
        assert.equal(glyph, "home");
        return font;
      },
    },
  });
  assert.equal(window.dataLayer, dataLayer);
  assert.equal(dataLayer[0].existing, true);
  assert.equal(dataLayer[1][0], "js");
  assert.deepEqual(Array.from(dataLayer[2]), ["config", "G-TEST123"]);
  assert.ok(!classes.has("km-icons-ready"));
  resolve([{}]);
  await font;
  assert.ok(classes.has("km-icons-ready"));
});

test("leaves analytics disabled without a measurement ID and restores icons on a timeout", async () => {
  const font = Promise.resolve([]);
  const { classes, dataLayer, timers, window } = boot({ fonts: { load: () => font } });
  assert.equal(window.gtag, undefined);
  assert.equal(dataLayer.length, 1);
  await font;
  assert.ok(!classes.has("km-icons-ready"));
  assert.equal(timers[0][1], 12000);
  timers[0][0]();
  assert.ok(classes.has("km-icons-ready"));
});

test("falls back immediately without the browser font API", () => {
  assert.ok(boot().classes.has("km-icons-ready"));
});
