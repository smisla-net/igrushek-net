/**
 * Studio-approved inline navigation. Run from the project root with Node 22+,
 * lucide-react 0.555, react/react-dom 19 and sharp 0.35.6. Add --check for a dry run.
 * Keep the Lucide attribution in app/art/LUCIDE.txt with these four assets.
 */
const { createElement } = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const { Sun, Layers3, Trophy, LayoutGrid } = require("lucide-react");
const sharp = require("sharp");
const fs = require("node:fs/promises");
const path = require("node:path");
const { light } = require("../app/art/colors.json");

async function draw() {
  const directory = path.join(__dirname, "..", "app", "art", "modes");
  const check = process.argv.includes("--check");
  if (!check) await fs.mkdir(directory, { recursive: true });
  for (const [key, Icon] of Object.entries({
    daily: Sun, series: Layers3, party: Trophy, categories: LayoutGrid
  })) {
    const svg = renderToStaticMarkup(createElement(Icon, {
      color: light.label, size: 160, strokeWidth: 2.5,
    }));
    const background = key === "categories" ? light.ink : light.red;
    const bytes = await sharp({ create: { width: 256, height: 256, channels: 3, background } })
      .composite([{ input: Buffer.from(svg), gravity: "centre" }])
      .jpeg({ quality: 92, chromaSubsampling: "4:4:4" }).toBuffer();
    const target = path.join(directory, key + ".jpg");
    if (!check) await fs.writeFile(target, bytes);
    else if (!(await fs.readFile(target)).equals(bytes)) throw new Error("Outdated thumbnail " + key);
  }
}

draw().catch(error => { console.error(error); process.exitCode = 1; });
