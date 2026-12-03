const fs = require('node:fs');
const path = require('node:path');
const parseCss = require('postcss-safe-parser');

function mergeRanges(ranges) {
  const merged = [];
  for (const range of ranges.sort((a, b) => a.start - b.start)) {
    const last = merged.at(-1);
    if (last && range.start <= last.end) {
      last.end = Math.max(last.end, range.end);
    } else {
      merged.push({ ...range });
    }
  }
  return merged;
}

function collect(files, entries, origin) {
  for (const { url, text, ranges } of entries) {
    if (!url.startsWith(`${origin}/static/css/`)) continue;
    const key = new URL(url).pathname;
    const file = files.get(key) || { text, ranges: [] };
    file.ranges.push(...ranges);
    files.set(key, file);
  }
}

function writeCoverage(output, files) {
  const report = [];
  for (const [name, { text, ranges }] of [...files].sort(([a], [b]) => a.localeCompare(b))) {
    const merged = mergeRanges(ranges);
    const unobserved = [];
    parseCss(text).walkRules(rule => {
      if (rule.parent.type === 'atrule' && rule.parent.name.endsWith('keyframes')) return;
      const start = rule.source.start.offset;
      const end = rule.source.end.offset;
      if (!merged.some(range => range.start < end && range.end > start)) {
        unobserved.push({ line: rule.source.start.line, selector: rule.selector });
      }
    });
    report.push({ name, bytes: Buffer.byteLength(text), unobserved });
  }
  fs.writeFileSync(path.join(output, '..', 'css-coverage.json'), JSON.stringify(report, null, 2) + '\n');
}

module.exports = { collect, writeCoverage };
