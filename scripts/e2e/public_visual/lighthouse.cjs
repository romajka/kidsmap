const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require(process.env.KIDSMAP_PLAYWRIGHT_MODULE || 'playwright');

const routeKeys = ['home-az', 'catalog-ru', 'place-ru', 'events-ru', 'specialists-ru'];
const numberOfRuns = 3;
const cli = require.resolve('@lhci/cli/src/cli.js');

function median(values) {
  return [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)];
}

function sample(report, origin, homeGallery) {
  assert(!report.runtimeError, report.runtimeError?.message);
  assert.equal(new URL(report.finalDisplayedUrl).pathname, new URL(report.requestedUrl).pathname);
  const performance = report.categories.performance.score;
  const requests = report.audits['network-requests'].details.items.filter(request =>
    new URL(request.url).origin === origin,
  );
  for (const asset of [
    /\/static\/css\/public_base\.[a-f0-9]{12}\.css$/,
    /\/static\/js\/public_shell\.[a-f0-9]{12}\.js$/,
  ]) {
    const resource = requests.find(request => asset.test(new URL(request.url).pathname));
    assert.ok(resource && resource.transferSize > 0 && resource.transferSize < resource.resourceSize,
      `Lighthouse must download a compressed manifest asset matching ${asset}`);
  }
  if (homeGallery) {
    const imagePaths = requests.filter(request => request.resourceType === 'Image')
      .map(request => new URL(request.url).pathname);
    assert.ok(homeGallery.first_variants.some(url => imagePaths.includes(url)),
      'Lighthouse must load an adaptive variant of the first homepage photo');
    assert.ok(!homeGallery.originals.some(url => imagePaths.includes(url)),
      'Lighthouse should use homepage gallery derivatives');
  }
  const size = type => requests.filter(request => request.resourceType === type)
    .reduce((sum, request) => sum + request.resourceSize, 0);
  const transfer = type => requests.filter(request => request.resourceType === type)
    .reduce((sum, request) => sum + request.transferSize, 0);
  return {
    performance,
    cssBytes: size('Stylesheet'),
    jsBytes: size('Script'),
    cssTransferBytes: transfer('Stylesheet'),
    jsTransferBytes: transfer('Script'),
    imageBytes: size('Image'),
    jsRequests: requests.filter(request => request.resourceType === 'Script').length,
    requests: requests.length,
    lcpMs: report.audits['largest-contentful-paint'].numericValue,
    tbtMs: report.audits['total-blocking-time'].numericValue,
    cls: report.audits['cumulative-layout-shift'].numericValue,
    browserBenchmark: report.environment.benchmarkIndex,
  };
}

function main() {
  const [manifest, origin, output, ...options] = process.argv.slice(2);
  const fixture = JSON.parse(fs.readFileSync(manifest, 'utf8'));
  assert(fixture.home_gallery, 'Prepare the responsive homepage gallery before running Lighthouse');
  const routes = Object.fromEntries(fixture.routes);
  const urls = routeKeys.map(key => new URL(routes[key], origin).href);
  const outputDir = path.join(output, 'lighthouse');
  fs.mkdirSync(outputDir, { recursive: true });
  const result = spawnSync(process.execPath, [
    cli, 'collect', '--no-lighthouserc',
    `--numberOfRuns=${numberOfRuns}`, `--chromePath=${chromium.executablePath()}`,
    // Chromium bypasses the proxy for loopback. External services cannot affect fixture metrics.
    '--settings.chromeFlags=--no-sandbox --disable-dev-shm-usage --proxy-server=http://127.0.0.1:9',
    '--settings.onlyCategories=performance',
    ...urls.map(url => `--url=${url}`),
  ], { cwd: outputDir, stdio: 'inherit' });
  assert.equal(result.status, 0, result.error?.message || 'Lighthouse collection failed');
  const directory = path.join(outputDir, '.lighthouseci');
  const reports = fs.readdirSync(directory).filter(name => /^lhr-.*\.json$/.test(name))
    .map(name => JSON.parse(fs.readFileSync(path.join(directory, name), 'utf8')));
  const medians = {};
  const evidence = {};
  for (const [index, key] of routeKeys.entries()) {
    const homeGallery = key === 'home-az' ? fixture.home_gallery : undefined;
    const samples = reports.filter(report => report.requestedUrl === urls[index])
      .map(report => sample(report, origin, homeGallery));
    assert.equal(samples.length, numberOfRuns, `${key}: expected ${numberOfRuns} reports`);
    const values = Object.fromEntries(Object.keys(samples[0]).map(metric =>
      [metric, median(samples.map(entry => entry[metric]))],
    ));
    medians[key] = values;
    evidence[key] = { median: values, samples };
  }
  fs.writeFileSync(path.join(outputDir, 'medians.json'), JSON.stringify(evidence, null, 2) + '\n');
  console.table(medians);
  if (!options.includes('--measure')) {
    const thresholds = require('./lighthouse-budgets.json');
    const failures = [];
    for (const [key, values] of Object.entries(medians)) {
      const budget = thresholds[key];
      for (const [field, limit] of Object.entries(budget)) {
        const actual = values[field];
        assert(Number.isFinite(actual), `${key}: invalid value for ${field}`);
        if (field === 'performance' ? actual < limit : actual > limit) {
          failures.push(`${key} ${field}: ${actual}, threshold ${limit}`);
        }
      }
    }
    assert.deepEqual(failures, [], 'Mobile Lighthouse budgets');
  }
}

main();
