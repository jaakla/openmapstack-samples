// Copy the shared analytics runtime and Vite plugin into each Vite project, so a
// project folder builds on its own. shared/ stays the only place to edit them.
//   node shared/sync-analytics.mjs          write the copies
//   node shared/sync-analytics.mjs --check  report copies that differ, write nothing
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const vendoredSites = ['pv-location', 'toompea-3d', 'battlefield-visibility'];
export const vendoredFiles = ['analytics.js', 'vite-analytics.mjs'];
const repository = fileURLToPath(new URL('..', import.meta.url));

function read(file) {
  try { return readFileSync(file); } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

// Copies under root that are missing or not byte-identical to shared/.
export function staleCopies(root = repository) {
  const stale = [];
  for (const site of vendoredSites) for (const file of vendoredFiles) {
    const copy = read(path.join(root, site, 'analytics', file));
    if (!copy?.equals(readFileSync(path.join(root, 'shared', file)))) stale.push(`${site}/analytics/${file}`);
  }
  return stale;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const stale = staleCopies();
  if (process.argv.includes('--check')) {
    for (const copy of stale) console.error(`${copy} differs from shared/; run node shared/sync-analytics.mjs`);
    process.exitCode = stale.length ? 1 : 0;
  } else {
    for (const copy of stale) {
      const target = path.join(repository, copy);
      mkdirSync(path.dirname(target), { recursive: true });
      writeFileSync(target, readFileSync(path.join(repository, 'shared', path.basename(copy))));
      console.log(`updated ${copy}`);
    }
  }
}
