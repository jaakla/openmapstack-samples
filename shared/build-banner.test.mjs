import assert from 'node:assert/strict';
import { mkdtemp, mkdir, readFile, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { addBanner, addBanners, BANNER, DEMOS, tag } from './build-banner.mjs';

test('the banner tag goes once, before the end of the body', () => {
  const html = addBanner('<html><body><p>map</p></body></html>', 'pv-location');
  assert.equal(html, `<html><body><p>map</p>${tag('pv-location')}\n</body></html>`);
  assert.equal(html.split(BANNER).length, 2);
});

test('the tag is a classic deferred script with the demo id and no other data attribute', () => {
  const attributes = tag('tartu-school-walk');
  assert.equal(attributes, `<script src="${BANNER}" data-demo="tartu-school-walk" defer></script>`);
  assert.match(attributes, / defer>/);
  assert.doesNotMatch(attributes, /type="module"/);
});

test('a page that already has the banner, or has no body end, stops the build', () => {
  assert.throws(() => addBanner(addBanner('<body></body>', 'pv-location'), 'pv-location'), /already loads/);
  assert.throws(() => addBanner('<p>no body</p>', 'pv-location'), /no <\/body>/);
});

test('the four demos whose page has room for the card are listed, each under its own folder name', () => {
  assert.deepEqual(Object.keys(DEMOS).sort(), [
    'estonia-embeddings-browser',
    'pv-location',
    'tallinn-tram-options',
    'tartu-school-walk',
  ]);
  for (const [folder, demo] of Object.entries(DEMOS)) assert.equal(demo, folder);
});

test('every listed demo page in the site gets its own id; other pages are not touched', async () => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'banner-'));
  for (const folder of [...Object.keys(DEMOS), 'toompea-3d']) {
    await mkdir(path.join(root, folder));
    await writeFile(path.join(root, folder, 'index.html'), '<body>x</body>');
  }
  await addBanners(root);
  for (const [folder, demo] of Object.entries(DEMOS)) {
    assert.match(await readFile(path.join(root, folder, 'index.html'), 'utf8'), new RegExp(`data-demo="${demo}"`));
  }
  assert.equal(await readFile(path.join(root, 'toompea-3d', 'index.html'), 'utf8'), '<body>x</body>');
});
