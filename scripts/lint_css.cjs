const fs = require('node:fs');
const parseCss = require('postcss-safe-parser');
const { hexValues } = require('./audit_css_tokens.cjs');

const source = fs.readFileSync(0, 'utf8');
const findings = [];
parseCss(source, { from: process.argv[2] }).walkDecls(declaration => {
  const { prop, value, important } = declaration;
  const { line, column } = declaration.source.start;
  const add = (code, message) => findings.push({ code, message, line, column });
  for (const color of hexValues(value)) add('css-hex', `HEX ${color}`);
  if (important) add('css-important', `!important on ${prop}`);
  if (prop === 'z-index' && /^\+?\d+$/.test(value) && Number(value) > 100) {
    add('css-z-index', `z-index ${value} exceeds 100`);
  }
});
process.stdout.write(JSON.stringify(findings));
