const fs = require('node:fs');
const path = require('node:path');
const postcss = require('postcss');
const safeParser = require('postcss-safe-parser');
const parseValue = require('postcss-value-parser');

const root = path.resolve(__dirname, '..');
const hexPattern = /^#(?:[a-f\d]{3,4}|[a-f\d]{6}|[a-f\d]{8})$/i;
const spaces = /^(?:margin|padding|gap|row-gap|column-gap)(?:-|$)/;
const sorted = values => [...values].sort(([a, x], [b, y]) => y.count - x.count || a.localeCompare(b));

function add(group, value, file) {
  const entry = group.get(value) || { count: 0, files: new Set() };
  entry.count++;
  entry.files.add(file);
  group.set(value, entry);
}

function normalizeHex(value) {
  const color = value.toLowerCase();
  return color.length > 5 ? color : '#' + [...color.slice(1)].map(digit => digit.repeat(2)).join('');
}

function hexValues(value) {
  const colors = [];
  parseValue(value).walk(node => {
    if (node.type === 'function' && node.value.toLowerCase() === 'url') return false;
    if (node.type === 'word' && hexPattern.test(node.value)) colors.push(normalizeHex(node.value));
  });
  return colors;
}

function cssFiles(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap(entry => {
    const file = path.join(dir, entry.name);
    return entry.isDirectory() ? cssFiles(file) : entry.name.endsWith('.css') ? [file] : [];
  }).sort();
}

function lab(hex) {
  const [r, g, b] = hex.slice(1).match(/../g).slice(0, 3).map(pair => {
    const value = parseInt(pair, 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  const [x, y, z] = [
    (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047,
    0.2126729 * r + 0.7151522 * g + 0.0721750 * b,
    (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883,
  ].map(value => value > 216 / 24389 ? Math.cbrt(value) : (24389 / 27 * value + 16) / 116);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
}

function closePalette(colors) {
  const opaque = sorted(colors).filter(([color]) => color.length === 7);
  const palette = opaque.map(([color]) => ({ color, lab: lab(color) }));
  const used = new Set();
  const groups = new Map();
  for (const base of palette) {
    if (used.has(base.color)) continue;
    const matches = palette.filter(candidate =>
      candidate !== base && !used.has(candidate.color)
      && Math.hypot(...candidate.lab.map((value, i) => value - base.lab[i])) < 3,
    );
    used.add(base.color);
    for (const candidate of matches) used.add(candidate.color);
    if (matches.length) groups.set(base.color, matches.map(entry => entry.color));
  }
  return groups;
}

function code(value) {
  return '\x60' + value.replaceAll('\x60', '&#96;').replaceAll('|', '\\|').replace(/\s+/g, ' ') + '\x60';
}

function table(entries, includeFiles = false) {
  return [
    includeFiles ? '| Значение | Вхождения | Файлы |' : '| Значение | Вхождения |',
    includeFiles ? '| --- | ---: | --- |' : '| --- | ---: |',
    ...entries.map(([key, { count, files }]) =>
      `| ${code(key)} | ${count} |${includeFiles ? ' ' + [...files].map(code).join(', ') + ' |' : ''}`,
    ),
  ];
}

function main() {
  const groups = {
    colors: new Map(), typography: new Map(), spacing: new Map(), stack: new Map(),
    breakpoints: new Map(), variables: new Map(),
  };
  const unread = [];
  let important = 0;
  const staticDir = path.join(root, 'static/css');
  const files = cssFiles(staticDir);
  for (const file of files) {
    const name = path.relative(staticDir, file);
    let ast;
    try {
      ast = postcss.parse(fs.readFileSync(file, 'utf8'), { from: name });
    } catch (error) {
      unread.push(`- ${code(name)} — строка ${error.line}, ${error.reason || error.message}`);
      ast = safeParser(fs.readFileSync(file, 'utf8'), { from: name });
    }
    ast.walkDecls(({ prop, value, important: isImportant }) => {
      if (isImportant) important++;
      for (const color of hexValues(value)) add(groups.colors, color, name);
      if (prop === 'font-size') add(groups.typography, value, name);
      if (spaces.test(prop)) add(groups.spacing, `${prop}: ${value}`, name);
      if (prop === 'z-index') add(groups.stack, value, name);
      if (prop.startsWith('--')) add(groups.variables, prop, name);
    });
    ast.walkAtRules('media', ({ params }) => {
      const widths = params.matchAll(/\(([\w-]*\bwidth)\s*(:|[<>]=?)\s*([\d.]+(?:px|em|rem))\)/gi);
      for (const [, feature, operator, value] of widths) {
        add(groups.breakpoints, `${feature}${operator} ${value}`, name);
      }
    });
  }
  const { colors, typography, spacing, stack, breakpoints, variables } = groups;
  const palette = closePalette(colors);
  const lines = [
    '# Инвентаризация публичных CSS KidsMap',
    '',
    `Область: ${files.length} CSS-файлов в static/css. Синтаксис разобран через PostCSS.`,
    `Уникальных HEX-цветов — ${colors.size}, размеров шрифта — ${typography.size}, CSS-переменных — ${variables.size}, объявлений с !important — ${important}.`,
    'В таблицах указаны объявления во всех файлах, включая правила для разных размеров экрана.',
    '',
    '## 60 наиболее частых HEX-цветов',
    '',
    ...table(sorted(colors).slice(0, 60), true),
    '',
    '## Близкие непрозрачные оттенки',
    '',
    'Группы образованы вокруг наиболее частого цвета, расстояние CIE76 ΔE меньше 3. Цвета с альфа-каналом учтены в общей таблице.',
    '',
    '| Основной цвет | Близкие оттенки |',
    '| --- | --- |',
    ...[...palette].map(([color, matches]) => `| ${code(color)} | ${matches.map(code).join(', ')} |`),
    '',
    '## Размеры шрифта',
    '',
    ...table(sorted(typography)),
    '',
    '## Отступы',
    '',
    ...table(sorted(spacing)),
    '',
    '## Слои z-index',
    '',
    ...table(sorted(stack), true),
    '',
    '## Условия ширины в медиазапросах',
    '',
    ...table(sorted(breakpoints), true),
    '',
    '## Существующие CSS-переменные',
    '',
    ...table(sorted(variables), true),
    '',
  ];
  if (unread.length) {
    lines.push('## Файлы с ошибками синтаксиса', '',
      'Для подсчёта разобраны в режиме восстановления. Исходники сохранены без исправлений.', '',
      ...unread, '');
  }
  process.stdout.write(lines.join('\n'));
}

if (require.main === module) main();
module.exports = { hexValues };
