const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {JSDOM} = require(process.env.KIDSMAP_JSDOM || 'jsdom');

const bootstrap = readFileSync('static/js/place_nearby_boot.js', 'utf8');
const controlsSource = readFileSync('static/js/place_nearby.js', 'utf8');
const tick = () => new Promise(resolve => setImmediate(resolve));

function setup(hash = '') {
  const dom = new JSDOM(`
    <head>
      <template data-place-nearby-styles><link rel="stylesheet" href="/cards.css"></template>
      <template data-place-nearby-styles><link rel="stylesheet" href="/rail.css"></template>
    </head>
    <section id="nearby" data-nearby data-nearby-script="/nearby.js">
      <div data-nearby-controls hidden>
        <button data-nearby-prev>Previous</button><button data-nearby-next>Next</button>
      </div>
      <div data-nearby-rail><a href="/place/park/">Park</a><a href="/place/school/">School</a></div>
      <div data-nearby-dots></div>
    </section>
  `, {url: 'https://example.test/place/one/' + hash, runScripts: 'outside-only'});
  const {window} = dom;
  const section = window.document.querySelector('[data-nearby]');
  const controls = section.querySelector('[data-nearby-controls]');
  const rail = section.querySelector('[data-nearby-rail]');
  const requests = [];
  const observers = [];
  Object.defineProperties(rail, {scrollWidth: {value: 600}, clientWidth: {value: 300}});
  rail.firstElementChild.getBoundingClientRect = () => ({width: 300});
  window.matchMedia = () => ({matches: true});
  window.IntersectionObserver = class {
    constructor(callback) {
      this.enter = () => callback([{isIntersecting: true}]);
      this.disconnect = () => { this.disconnected = true; };
      observers.push(this);
    }
    observe() {}
  };
  window.KidsMapLoadDeferredStyle = anchor => new Promise(resolve => {
    requests.push({href: anchor.content.querySelector('link').getAttribute('href'), resolve});
  });
  window.eval(bootstrap);
  window.document.dispatchEvent(new window.Event('DOMContentLoaded'));
  const controlsScript = () => window.document.querySelector('script[src="/nearby.js"]');
  const finishControls = () => {
    window.eval(controlsSource);
    controlsScript().dispatchEvent(new window.Event('load'));
  };
  return {window, section, controls, rail, requests, observers, controlsScript, finishControls};
}

test('nearby links work before enhancements and can retry an unavailable stylesheet', async () => {
  const s = setup();
  try {
    assert.equal(s.requests.length, 0);
    assert.equal(s.controlsScript(), null);
    assert.equal(s.controls.hidden, true);
    assert.equal(s.rail.firstElementChild.getAttribute('href'), '/place/park/');

    s.observers[0].enter();
    assert.deepEqual(s.requests.map(item => item.href), ['/cards.css', '/rail.css']);
    s.requests[0].resolve(true);
    s.requests[1].resolve(false);
    await tick();
    assert.equal(s.controls.hidden, true);
    assert.equal(s.section.hasAttribute('data-nearby-animate'), false);
    assert.equal(s.controlsScript(), null);

    s.rail.firstElementChild.dispatchEvent(new s.window.FocusEvent('focusin', {bubbles: true}));
    assert.equal(s.requests.length, 4);
    s.requests.slice(2).forEach(item => item.resolve(true));
    await tick();
    assert.equal(s.controls.hidden, true);
    assert.ok(s.controlsScript());
    s.finishControls();
    assert.equal(s.controls.hidden, false);
    assert.equal(s.section.querySelector('[data-nearby-next]').getAttribute('aria-disabled'), 'false');
    assert.equal(s.observers[0].disconnected, true);
  } finally {
    s.window.close();
  }
});

test('a direct link to nearby places requests styles immediately', async () => {
  const s = setup('#nearby');
  try {
    assert.equal(s.requests.length, 2);
    s.requests.forEach(item => item.resolve(true));
    await tick();
    assert.equal(s.controls.hidden, true);
    assert.ok(s.controlsScript());
    s.finishControls();
    assert.equal(s.controls.hidden, false);
  } finally {
    s.window.close();
  }
});

test('an unavailable controls script can retry on interaction', async () => {
  const s = setup();
  try {
    s.observers[0].enter();
    s.requests.forEach(item => item.resolve(true));
    await tick();
    s.controlsScript().dispatchEvent(new s.window.Event('error'));
    assert.equal(s.controlsScript(), null);
    assert.equal(s.controls.hidden, true);

    s.rail.firstElementChild.dispatchEvent(new s.window.FocusEvent('focusin', {bubbles: true}));
    s.requests.slice(2).forEach(item => item.resolve(true));
    await tick();
    s.finishControls();
    assert.equal(s.controls.hidden, false);
  } finally {
    s.window.close();
  }
});
