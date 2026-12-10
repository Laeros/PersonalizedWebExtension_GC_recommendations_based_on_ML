// Fotografía (PNG) cada página de evidencia listada en manifest.json.
// Uso (desde la raíz):  node 03-pruebas-capitulo-IV/herramientas/capturar_html.mjs <dir_html> <dir_png>
// Reutiliza el Playwright instalado en 02-extension-frontend.
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

const [htmlDir, pngDir] = process.argv.slice(2).map((p) => path.resolve(p));
const require = createRequire(path.resolve('02-extension-frontend/package.json'));
const { chromium } = require('@playwright/test');

const manifest = JSON.parse(fs.readFileSync(path.join(htmlDir, 'manifest.json'), 'utf8'));
fs.mkdirSync(pngDir, { recursive: true });
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1240, height: 900 }, deviceScaleFactor: 2 });
for (const item of manifest) {
  await page.goto(pathToFileURL(item.html).href);
  await page.locator('#capture').screenshot({ path: path.join(pngDir, `${item.name}.png`) });
  console.log(`ok ${item.name}.png`);
}
await browser.close();
