// Adds the "Build this for my area" banner to the assembled pages of the demos that have a
// prompt in openmapstack-skills (site/build/prompts.json). It runs on the assembled site, so
// the committed dashboards and their run records stay as their pipelines wrote them.
// The banner is described in openmapstack-skills docs/build-for-my-area.md.
import { readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

export const BANNER = 'https://jaakla.github.io/openmapstack-skills/build/banner.js';
// Folder in the site -> demo id in prompts.json.
export const DEMOS = {
  'tartu-school-walk': 'tartu-school-walk',
  'pv-location': 'pv-location',
  'tallinn-tram-options': 'tallinn-tram-options',
  'estonia-embeddings-browser': 'estonia-embeddings-browser',
};
// toompea-3d and urban-network-audit have a prompt too, but the card would cover their header
// controls (the atlas navigation; the Walk and Cycling switch), so they wait for a card that
// can be placed lower.

export function tag(demo) {
  return `<script src="${BANNER}" data-demo="${demo}" defer></script>`;
}

export function addBanner(html, demo) {
  if (html.includes(BANNER)) throw new Error(`${demo}: the page already loads the banner`);
  const end = html.lastIndexOf('</body>');
  if (end < 0) throw new Error(`${demo}: no </body> to add the banner before`);
  return `${html.slice(0, end)}${tag(demo)}\n${html.slice(end)}`;
}

export async function addBanners(root) {
  for (const [folder, demo] of Object.entries(DEMOS)) {
    const file = path.join(root, folder, 'index.html');
    await writeFile(file, addBanner(await readFile(file, 'utf8'), demo));
    console.log(`${folder}: build banner added`);
  }
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  await addBanners(path.resolve(process.argv[2] || '_site'));
}
