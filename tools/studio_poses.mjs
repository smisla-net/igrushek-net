/**
 * Export the studio's Telegram characters without sticker lettering. Only the
 * resulting WebP files go into the bot. The identity repository is read-only.
 * node tools/studio_poses.mjs [path/to/identity]
 */
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const studio = resolve(process.argv[2] || join(root, "../smisla.net/site/identity"));
const telegram = join(studio, "telegram");
const output = join(root, "app/art/poses");
const { chromium } = createRequire(join(studio, "package.json"))("playwright");
const { sceneSeries, sheets } = await import(pathToFileURL(join(telegram, "tools/additions.mjs")));
const media = Object.fromEntries(sheets.map(key => [
  key,
  "data:image/png;base64," + readFileSync(join(telegram, "source/02", key + ".png"), "base64"),
]));
for (const key of ["studio", "gestures"]) {
  media[key] = "data:image/png;base64," + readFileSync(join(telegram, "source", key + ".png"), "base64");
}
media.wave = "data:image/webp;base64," + readFileSync(join(studio, "assets/art/mascot.webp"), "base64");
// Poses use the key frames from the studio's own Telegram export.
const poses = {
  playpad: 19, victory: 18, toss: 23, knight: 0,
  run: 0, present: 0, magic: 22, phone: 0,
  listen: 0, shush: 0, shout: 10, sent: 22,
  inspect: 0, fix: 0, ok: 0, heartfelt: 0,
};
const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  for (const file of ["draw.js", "scenes.js"]) {
    await page.addScriptTag({ path: join(telegram, "tools", file) });
  }
  await page.evaluate(async ({ media, sheets, sceneSeries }) => {
    await setup(media);
    buildScenes({ sheets, sceneSeries });
  }, { media, sheets, sceneSeries });
  mkdirSync(output, { recursive: true });
  for (const [id, frame] of Object.entries(poses)) {
    const webp = await page.evaluate(([id, frame]) => {
      const stage = canvas(640);
      const g = pen(stage);
      g.translate(64, 111);
      if (figures[id]) scene(g, id, frame / 60);
      else place(g, A[id], 256, 210, 440, 380);
      const rgba = g.getImageData(0, 0, 640, 640).data;
      let l = 640, t = 640, r = 0, b = 0;
      for (let i = 0; i < 640 ** 2; i++) {
        if (rgba[i * 4 + 3] < 32) continue;
        const x = i % 640, y = Math.floor(i / 640);
        l = Math.min(l, x);
        t = Math.min(t, y);
        r = Math.max(r, x);
        b = Math.max(b, y);
      }
      if (l <= 1 || t <= 1 || r >= 638 || b >= 638 || r <= l || b <= t) {
        throw new Error("Invalid illustration bounds for " + id);
      }
      const pose = cut(stage, l - 2, t - 2, r - l + 5, b - t + 5);
      return pose.toDataURL("image/webp", 0.94).split(",")[1];
    }, [id, frame]);
    writeFileSync(join(output, id + ".webp"), Buffer.from(webp, "base64"));
  }
} finally {
  await browser.close();
}
