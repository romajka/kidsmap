// From the repository root, after rebuilding mappy3d.js:
// NODE_PATH=.tmp/place-e2e-runtime/node_modules node assets/mappy3d/render-welcome.cjs
const {execFileSync} = require('node:child_process');
const path = require('node:path');
const {chromium} = require('playwright');

async function render() {
  const assets = path.resolve(__dirname, '../../static/3d');
  const browser = await chromium.launch({args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader']});
  try {
    const page = await browser.newPage({deviceScaleFactor: 2});
    await page.route('https://mappy.invalid/**', route => {
      const file = new URL(route.request().url()).pathname;
      if (file === '/') return route.fulfill({
        contentType: 'text/html', body: '<div style="width:96px;height:108px"></div>',
      });
      return route.fulfill({path: path.join(assets, file)});
    });
    await page.goto('https://mappy.invalid/');
    await page.evaluate(async () => {
      const {mountMappy} = await import('/mappy3d.js');
      window.bear = mountMappy(document.querySelector('div'), {
        src: '/mappy.glb', manual: true, mood: 'welcome', bubble: false,
        bleed: {top: .125, right: .125, bottom: .125, left: .125},
      });
      await new Promise((resolve, reject) => window.bear.on('ready', resolve).on('error', reject));
    });

    // Capture the whole 2.4 s wave and another 0.4 s to settle into the idle pose.
    const frames = [];
    for (let i = 0; i < 56; i++) {
      const frame = await page.evaluate(() => {
        window.bear.update(1 / 20);
        return document.querySelector('canvas').toDataURL().split(',')[1];
      });
      frames.push(Buffer.from(frame, 'base64'));
    }
    // WebP needs a seekable output so ffmpeg can write the play-once count.
    execFileSync('ffmpeg', [
      '-v', 'error', '-f', 'image2pipe', '-framerate', '20', '-i', 'pipe:0', '-vf', 'format=bgra',
      '-c:v', 'libwebp_anim', '-quality', '62', '-compression_level', '6', '-loop', '1',
      '-y', path.join(assets, 'mappy-wave.webp'),
    ], {input: Buffer.concat(frames)});
  } finally {
    await browser.close();
  }
}

render().catch(error => { console.error(error); process.exitCode = 1; });
