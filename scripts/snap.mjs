import { chromium } from "playwright-core";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const [input, output] = process.argv.slice(2);
if (!input || !output) {
  console.error("usage: node snap.mjs <file.svg|file.html|url> <out.png>");
  process.exit(2);
}
const url = /^https?:/i.test(input) ? input : pathToFileURL(resolve(input)).href;
const browser = await chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const page = await browser.newPage({ viewport: { width: 1280, height: 1280 } });
await page.goto(url, { waitUntil: "networkidle", timeout: 30000 });
const svg = await page.$("svg");
if (svg && !/^https?:/i.test(input)) {
  const box = await svg.boundingBox();
  const scale = box ? Math.min(1568 / Math.max(box.width, box.height, 1), 4) : 1;
  await page.setViewportSize({ width: Math.ceil((box?.width ?? 1280) * scale) || 1280, height: Math.ceil((box?.height ?? 1280) * scale) || 1280 });
  await page.evaluate((s) => { document.documentElement.style.zoom = String(s); }, scale);
  await page.screenshot({ path: output, omitBackground: false });
} else {
  await page.screenshot({ path: output, fullPage: !/^https?:/i.test(input) });
}
await browser.close();
console.log(JSON.stringify({ ok: true, image: resolve(output) }));
