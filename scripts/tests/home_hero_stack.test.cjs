const assert = require('node:assert/strict');
const fs = require('node:fs');
const { test } = require('node:test');
const { JSDOM } = require(process.env.KIDSMAP_JSDOM || '../../.tmp/phone-dom/node_modules/jsdom');

const source = fs.readFileSync('static/js/home_hero_stack.js', 'utf8');
const nextTask = () => new Promise(resolve => setImmediate(resolve));

function fixture() {
  const dom = new JSDOM(`
    <div class="home-hero-stack">
      <div class="km-pstack">
        <a data-km-pstack-card><img src="/first.jpg"></a>
        <button data-km-pstack-next>Next</button>
      </div>
    </div>`, { runScripts: 'outside-only', pretendToBeVisual: true });
  const { window } = dom;
  const root = window.document.querySelector('.km-pstack');
  const photo = root.querySelector('img');
  const timers = new Map();
  let complete = false;
  let observer;
  let resolvePhoto;
  let rejectPhoto;
  let advanceCount = 0;

  Object.defineProperty(photo, 'complete', { get: () => complete });
  photo.decode = () => new Promise((resolve, reject) => {
    resolvePhoto = resolve;
    rejectPhoto = reject;
  });
  root.querySelector('button').addEventListener('click', () => { advanceCount++; });
  window.setTimeout = (callback, delay) => {
    const key = Symbol();
    timers.set(key, { callback, delay });
    return key;
  };
  window.clearTimeout = id => timers.delete(id);
  window.IntersectionObserver = class {
    constructor(callback) { observer = callback; }
    observe() {}
  };

  window.eval(source);
  observer([{ isIntersecting: true }]);
  return {
    dom, root, timers,
    count: () => advanceCount,
    finishPhoto() { complete = true; resolvePhoto(); },
    failPhoto() { complete = true; rejectPhoto(new Error('Cannot decode photo')); },
  };
}

test('autoplay grants the leading photo its full display interval after decoding', async () => {
  const { dom, root, timers, count, finishPhoto } = fixture();
  try {
    assert.equal(timers.size, 0);
    assert.equal(root.classList.contains('is-auto'), false);

    finishPhoto();
    await nextTask();
    assert.equal(root.classList.contains('is-auto'), true);
    assert.equal(timers.size, 1);
    const [{ callback, delay }] = [...timers.values()];
    assert.equal(delay, 4600);
    callback();
    assert.equal(count(), 1);
  } finally { dom.window.close(); }
});

test('visitor focus stops autoplay even if the first photo has not decoded', async () => {
  const { dom, root, timers, finishPhoto } = fixture();
  try {
    root.dispatchEvent(new dom.window.Event('focusin'));
    assert.equal(timers.size, 0);
    finishPhoto();
    await nextTask();
    assert.equal(timers.size, 0);
  } finally { dom.window.close(); }
});

test('a broken leading photo does not prevent advancing to the next photo', async () => {
  const { dom, timers, count, failPhoto } = fixture();
  try {
    assert.equal(timers.size, 0);
    failPhoto();
    await nextTask();
    assert.equal(timers.size, 1);
    [...timers.values()][0].callback();
    assert.equal(count(), 1);
  } finally { dom.window.close(); }
});
