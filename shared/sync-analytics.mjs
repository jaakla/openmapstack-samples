// Copy the shared analytics runtime and Vite plugin into each Vite project, so a
// project folder builds on its own. shared/ stays the only place to edit them.
//   node shared/sync-analytics.mjs          write the copies
//   node shared/sync-analytics.mjs --check  report problems, write nothing
// Anything else in a project's analytics/ folder is reported and never deleted.
import { lstatSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const vendoredSites = ['pv-location', 'toompea-3d', 'battlefield-visibility'];
export const vendoredFiles = ['analytics.js', 'vite-analytics.mjs'];
const repository = fileURLToPath(new URL('..', import.meta.url));

function entries(folder) {
  try { return readdirSync(folder, { withFileTypes: true }); } catch (error) {
    if (error.code === 'ENOENT') return [];
    throw error;
  }
}

// Every difference between shared/ and the complete content of each analytics/ folder:
// a 'missing' or 'changed' copy, or an 'unexpected' entry (extra, or not a regular file).
export function copyProblems(root = repository) {
  const problems = [];
  for (const site of vendoredSites) {
    const folder = path.join(root, site, 'analytics');
    // A link to another folder would pass the comparison but dangle once the project is copied.
    if (lstatSync(folder, { throwIfNoEntry: false })?.isDirectory() === false) {
      problems.push({ copy: `${site}/analytics`, problem: 'unexpected' });
      continue;
    }
    const found = new Map(entries(folder).map(entry => [entry.name, entry.isFile()]));
    for (const file of vendoredFiles) {
      const copy = `${site}/analytics/${file}`;
      if (!found.has(file)) problems.push({ copy, problem: 'missing' });
      else if (found.get(file) && !readFileSync(path.join(folder, file)).equals(readFileSync(path.join(root, 'shared', file)))) {
        problems.push({ copy, problem: 'changed' });
      }
    }
    for (const [name, isFile] of found) {
      if (!isFile || !vendoredFiles.includes(name)) problems.push({ copy: `${site}/analytics/${name}`, problem: 'unexpected' });
    }
  }
  return problems;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const check = process.argv.includes('--check');
  for (const { copy, problem } of copyProblems()) {
    if (problem === 'unexpected') {
      console.error(`${copy}: unexpected; remove it by hand`);
      process.exitCode = 1;
    } else if (check) {
      console.error(`${copy}: ${problem}; run node shared/sync-analytics.mjs`);
      process.exitCode = 1;
    } else {
      const target = path.join(repository, copy);
      mkdirSync(path.dirname(target), { recursive: true });
      writeFileSync(target, readFileSync(path.join(repository, 'shared', path.basename(copy))));
      console.log(`updated ${copy}`);
    }
  }
}
