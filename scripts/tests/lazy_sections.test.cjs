const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {JSDOM} = require(process.env.KIDSMAP_JSDOM || '../../.tmp/phone-dom/node_modules/jsdom');

test('a visible section loads its map styles and scripts once and in order', async () => {
  const dom = new JSDOM('<section id="map"></section><template data-scripts-near="#map">' +
    '<link rel="stylesheet" href="/map.css">' +
    '<script src="/tools.js"></script><script src="/map.js" data-language="az"></script></template>',
    {runScripts: 'outside-only'});
  const {window} = dom;
  try {
    let observe;
    const map = window.document.querySelector('#map');
    map.getClientRects = () => [{}];
    window.IntersectionObserver = class {
      constructor(callback) { observe = callback; }
      observe() {}
      disconnect() {}
    };
    window.eval(fs.readFileSync('static/js/lazy_sections.js', 'utf8'));
    const styles = () => [...window.document.head.querySelectorAll('link')];
    const scripts = () => [...window.document.head.querySelectorAll('script')];
    observe([{target: map, isIntersecting: false}]);
    assert.equal(styles().length, 0);
    assert.equal(scripts().length, 0);
    observe([{target: map, isIntersecting: true}]);
    assert.deepEqual(styles().map(link => link.getAttribute('href')), ['/map.css']);
    assert.equal(scripts().length, 0);
    styles()[0].dispatchEvent(new window.Event('error'));
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(styles().length, 0);
    assert.equal(scripts().length, 0);
    map.dispatchEvent(new window.Event('pointerdown'));
    styles()[0].dispatchEvent(new window.Event('load'));
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(scripts().map(s => s.getAttribute('src')), ['/tools.js']);
    map.dispatchEvent(new window.Event('focusin'));
    scripts()[0].dispatchEvent(new window.Event('load'));
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(scripts()[1].dataset.language, 'az');
    scripts()[1].dispatchEvent(new window.Event('load'));
    await new Promise(resolve => setImmediate(resolve));
    map.dispatchEvent(new window.Event('focusin'));
    assert.equal(scripts().length, 2);
    assert.equal(styles().length, 1);
  } finally { window.close(); }
});

test('search styles stay inert until requested, share the load, and retry in the original order', async () => {
  const dom = new JSDOM('<head><link rel="stylesheet" href="/controls.css">' +
    '<template data-search-suggestion-styles><link rel="stylesheet" href="/search.css"></template>' +
    '<link rel="stylesheet" href="/cards.css"></head>', {runScripts: 'outside-only'});
  const {window} = dom;
  try {
    window.eval(fs.readFileSync('static/js/lazy_sections.js', 'utf8'));
    const hrefs = () => [...window.document.head.querySelectorAll('link')].map(link => link.getAttribute('href'));
    const inserted = () => window.document.head.querySelector('[href="/search.css"]');
    assert.deepEqual(hrefs(), ['/controls.css', '/cards.css']);
    const failed = window.KidsMapLoadSearchStyles();
    assert.equal(failed, window.KidsMapLoadSearchStyles());
    inserted().dispatchEvent(new window.Event('error'));
    assert.equal(await failed, false);
    assert.deepEqual(hrefs(), ['/controls.css', '/cards.css']);
    const retried = window.KidsMapLoadSearchStyles();
    assert.deepEqual(hrefs(), ['/controls.css', '/search.css', '/cards.css']);
    inserted().dispatchEvent(new window.Event('load'));
    assert.equal(await retried, true);
    assert.equal(retried, window.KidsMapLoadSearchStyles());
  } finally { window.close(); }
});

test('a missing optional section stylesheet does not block its script', async () => {
  const dom = new JSDOM('<head><template data-scripts-near="#map">' +
    '<link rel="stylesheet" href="/map-results.css" data-section-optional>' +
    '<script src="/map.js"></script></template><link rel="stylesheet" href="/later.css"></head>' +
    '<body><section id="map"></section></body>', {runScripts: 'outside-only'});
  const {window} = dom;
  try {
    window.eval(fs.readFileSync('static/js/lazy_sections.js', 'utf8'));
    const stylesheet = () => window.document.head.querySelector('link[href="/map-results.css"]');
    assert.equal(stylesheet()?.nextElementSibling.getAttribute('href'), '/later.css');
    assert.equal(window.document.head.querySelector('script'), null);
    stylesheet().dispatchEvent(new window.Event('error'));
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(stylesheet(), null);
    assert.equal(window.document.head.querySelector('script')?.getAttribute('src'), '/map.js');
  } finally { window.close(); }
});

test('sections share an optional stylesheet and continue if it cannot load', async () => {
  const dom = new JSDOM('<head>' +
    '<template id="event-visuals" data-section-optional><link rel="stylesheet" href="/events.css"></template>' +
    '<link rel="stylesheet" href="/later.css"></head><body>' +
    '<section id="map"></section><section id="afisha"></section>' +
    '<template data-scripts-near="#map" data-section-styles="#event-visuals"><script src="/map.js"></script></template>' +
    '<template data-scripts-near="#afisha" data-section-styles="#event-visuals"><script src="/timer.js"></script></template>' +
    '</body>', {runScripts: 'outside-only'});
  const {window} = dom;
  try {
    window.eval(fs.readFileSync('static/js/lazy_sections.js', 'utf8'));
    const head = window.document.head;
    const shared = head.querySelectorAll('link[href="/events.css"]');
    assert.equal(shared.length, 1);
    assert.equal(shared[0].nextElementSibling.getAttribute('href'), '/later.css');
    assert.equal(head.querySelector('script'), null);

    shared[0].dispatchEvent(new window.Event('error'));
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(head.querySelector('link[href="/events.css"]'), null);
    assert.deepEqual([...head.querySelectorAll('script')].map(script => script.getAttribute('src')), ['/map.js', '/timer.js']);
  } finally { window.close(); }
});

test('a section waits for its styles at their original cascade positions and can retry one failure', async () => {
  const dom = new JSDOM('<head>' +
    '<template id="first"><link rel="stylesheet" href="/refinements.css"></template>' +
    '<link rel="stylesheet" href="/shared.css">' +
    '<template id="last"><link rel="stylesheet" href="/cards.css"></template>' +
    '</head><body><section id="rail"></section>' +
    '<template data-scripts-near="#rail" data-section-styles="#first, #last">' +
    '<script src="/rail.js"></script></template></body>', {runScripts: 'outside-only'});
  const {window} = dom;
  try {
    window.IntersectionObserver = class { observe() {} disconnect() {} };
    window.eval(fs.readFileSync('static/js/lazy_sections.js', 'utf8'));
    const rail = window.document.querySelector('#rail');
    const head = window.document.head;
    const styles = () => [...head.querySelectorAll('link')].map(link => link.getAttribute('href'));
    const finish = (href, result) => head.querySelector(`[href="${href}"]`).dispatchEvent(new window.Event(result));
    const tick = () => new Promise(resolve => setImmediate(resolve));

    assert.deepEqual(styles(), ['/shared.css']);
    rail.dispatchEvent(new window.Event('focusin'));
    assert.deepEqual(styles(), ['/refinements.css', '/shared.css', '/cards.css']);
    assert.equal(head.querySelector('script'), null);
    finish('/refinements.css', 'load');
    finish('/cards.css', 'error');
    await tick();
    assert.deepEqual(styles(), ['/refinements.css', '/shared.css']);
    assert.equal(head.querySelector('script'), null);

    rail.dispatchEvent(new window.Event('pointerdown'));
    assert.deepEqual(styles(), ['/refinements.css', '/shared.css', '/cards.css']);
    finish('/cards.css', 'load');
    await tick();
    const script = head.querySelector('script[src="/rail.js"]');
    assert.ok(script);
    script.dispatchEvent(new window.Event('load'));
    await tick();
    rail.dispatchEvent(new window.Event('focusin'));
    assert.equal(head.querySelectorAll('script').length, 1);
  } finally { window.close(); }
});

test('an on-demand script and a visible rail share one request and retry after a load failure', async () => {
  const dom = new JSDOM(
    '<template id="timer"><script src="/timer.js" defer></script></template>'
    + '<section id="rail"></section>'
    + '<template data-scripts-near="#rail" data-section-script="#timer"></template>',
    {runScripts: 'outside-only'},
  );
  const { window } = dom;
  try {
    window.IntersectionObserver = class { observe() {} disconnect() {} };
    window.eval(fs.readFileSync('static/js/lazy_sections.js', 'utf8'));

    const timer = window.document.getElementById('timer');
    const rail = window.document.getElementById('rail');
    const scripts = () => [...window.document.head.querySelectorAll('script[src="/timer.js"]')];
    const first = window.KidsMapLoadDeferredScript(timer);
    rail.dispatchEvent(new window.Event('focusin'));
    assert.equal(scripts().length, 1);
    scripts()[0].dispatchEvent(new window.Event('error'));
    assert.equal(await first, false);
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(scripts(), []);

    rail.dispatchEvent(new window.Event('focusin'));
    const retry = window.KidsMapLoadDeferredScript(timer);
    assert.equal(scripts().length, 1);
    assert(scripts()[0].defer);
    scripts()[0].dispatchEvent(new window.Event('load'));
    assert.equal(await retry, true);
    assert.equal(window.KidsMapLoadDeferredScript(timer), retry);
    assert.equal(scripts().length, 1);
  } finally { window.close(); }
});
