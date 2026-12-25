import { test } from 'node:test';
import assert from 'node:assert/strict';
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import vm from 'node:vm';
import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { analyticsPlugin } from './vite-analytics.mjs';
import { copyProblems, vendoredFiles, vendoredSites } from './sync-analytics.mjs';

const source = readFileSync(new URL('./analytics.js', import.meta.url), 'utf8');
test('shared source changes require updating each canonical build input pin', () => {
  const pin = createHash('sha256').update(source).update(readFileSync(new URL('./vite-analytics.mjs', import.meta.url))).digest('hex');
  for (const site of ['pv-location', 'toompea-3d', 'battlefield-visibility']) {
    const config = readFileSync(new URL(`../${site}/vite.config.js`, import.meta.url), 'utf8');
    assert(config.includes(`analyticsPlugin('${site}', '${pin}')`));
    assert.throws(() => analyticsPlugin(site, 'old-pin'), /analytics source pin/);
  }
});
function declaredDependencies(site) {
  const manifest = readFileSync(new URL(`../${site}/project.yaml`, import.meta.url), 'utf8');
  const block = manifest.match(/^    dependencies:\n((?:    - .*\n)+)/m)?.[1] || '';
  return block.split('\n').filter(Boolean).map(line => line.slice('    - '.length));
}
test('each Vite project vendors an identical copy, declares it and imports nothing from outside', () => {
  assert.deepEqual(copyProblems(), [], 'edit shared/, then run node shared/sync-analytics.mjs');
  for (const site of vendoredSites) {
    const config = readFileSync(new URL(`../${site}/vite.config.js`, import.meta.url), 'utf8');
    assert(config.includes("from './analytics/vite-analytics.mjs'"), `${site}: must import its own copy`);
    assert.doesNotMatch(config, /['"]\.\.\//, `${site}: must not read files outside the project`);
    // The clean rerun copies only declared dependencies: the folder, or each file in it.
    const dependencies = declaredDependencies(site);
    assert(dependencies.includes('analytics') || vendoredFiles.every(file => dependencies.includes(`analytics/${file}`)),
      `${site}: analytics copies are not declared dependencies`);
  }
});
test('an analytics folder that is a link to another project is reported', () => {
  const root = mkdtempSync(path.join(tmpdir(), 'analytics-copies-'));
  try {
    cpSync(fileURLToPath(new URL('.', import.meta.url)), path.join(root, 'shared'), { recursive: true });
    for (const site of vendoredSites) {
      mkdirSync(path.join(root, site));
      if (site !== 'pv-location') cpSync(path.join(root, 'shared'), path.join(root, site, 'analytics'), { recursive: true, filter: file => file === path.join(root, 'shared') || vendoredFiles.includes(path.basename(file)) });
    }
    symlinkSync('../toompea-3d/analytics', path.join(root, 'pv-location', 'analytics'));
    assert.deepEqual(copyProblems(root), [{ copy: 'pv-location/analytics', problem: 'unexpected' }]);
  } finally { rmSync(root, { recursive: true, force: true }); }
});
test('Toompea pipeline can hash every declared dependency', () => {
  // Its inventory opens each dependency as a file, so a declared folder stops the run.
  // Run the pipeline's own statements without importing its GIS packages. The other two
  // pipelines use the OpenMapStack inventory, which expands folders.
  const program = `
import ast, hashlib, json, sys
from pathlib import Path
ROOT = Path(sys.argv[1]); SOURCE = ROOT / 'data/source'
manifest = {'runtime': {'implementation': {'dependencies': json.loads(sys.argv[2])}}}
tree = ast.parse((ROOT / 'pipeline.py').read_text())
functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ('sha', 'inventory')]
main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
inputs = [n for n in main.body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'inputs']
assert len(functions) == 2 and len(inputs) == 1, 'pipeline.py inventory code was not found'
scope = globals()
exec(compile(ast.Module(functions + inputs, []), 'pipeline.py', 'exec'), scope)
print(json.dumps([item['path'] for item in scope['inputs']]))
`;
  const dependencies = declaredDependencies('toompea-3d');
  const root = fileURLToPath(new URL('../toompea-3d', import.meta.url));
  const hashed = JSON.parse(execFileSync('python3', ['-c', program, root, JSON.stringify(dependencies)], { encoding: 'utf8' }));
  for (const file of [...dependencies, ...vendoredFiles.map(name => `analytics/${name}`)]) {
    assert(hashed.includes(file), `${file} is missing from the input inventory`);
  }
});
function boot(options = {}) {
  const scripts = [], listeners = {}, values = new Map();
  const navigator = { onLine: true, webdriver: false, userAgent: 'Mozilla/5.0 Chrome/145', ...options.navigator };
  const document = {
    currentScript: { dataset: { site: options.site || 'tallinn-transit', release: 'abc123' } },
    referrer: '', head: { append: s => scripts.push(s) }, createElement: () => ({}),
    querySelector: () => null, addEventListener: (name, fn) => { listeners[name] = fn; },
  };
  const href = options.href || 'https://jaakla.github.io/openmapstack-samples/tallinn-transit/?address=SECRET#59.4,24.7';
  if (options.offline) values.set('tallinn-mode', 'offline');
  const window = {};
  const context = vm.createContext({ window, document, navigator, location: new URL(href), URL,
    localStorage: { getItem: key => values.get(key) || null }, performance: { now: () => 123 },
    setTimeout: () => 0, MutationObserver: class { observe() {} disconnect() {} },
  });
  vm.runInContext(source, context);
  return { window, context, scripts, listeners, navigator, values, config: window.posthog?._i[0][1] };
}

test('development, automation, privacy preferences and offline mode never load the SDK', () => {
  for (const options of [
    { href: 'http://localhost:5177/' }, { href: 'https://other.example/openmapstack-samples/' },
    { href: 'https://jaakla.github.io/another-repo/' }, { navigator: { webdriver: true } },
    { navigator: { onLine: false } }, { navigator: { doNotTrack: '1' } },
    { navigator: { globalPrivacyControl: true } }, { offline: true },
  ]) {
    const result = boot(options);
    assert.equal(result.scripts.length, 0);
    result.window.omsAnalytics.track('map_ready');
    assert.equal(result.window.posthog, undefined);
  }
});

test('production SDK assets and events use the proxy, with EU UI and privacy settings retained', () => {
  const { scripts, config, context } = boot();
  assert.equal(scripts.length, 1);
  assert.equal(scripts[0].async, true);
  assert.equal(config.api_host, 'https://a.trigonaut.ai');
  assert.equal(config.ui_host, 'https://eu.posthog.com');
  assert.equal(scripts[0].src, 'https://a.trigonaut.ai/static/array.js');
  assert.equal(config.autocapture, false);
  assert.equal(config.disable_session_recording, true);
  assert.equal(config.capture_performance.web_vitals, true);
  assert.equal(config.capture_performance.network_timing, false);
  assert.equal(config.person_profiles, 'never');
  vm.runInContext(source, context);
  assert.equal(scripts.length, 1);
});

test('outbound payloads remove query strings, coordinates, input and nested DOM data', () => {
  const { config } = boot();
  const event = config.before_send({ event: 'route_search_completed', properties: {
    token: 'public', distinct_id: 'anonymous', status: 'success', result_count: 3,
    address: 'SECRET', lat: 59.4, lon: 24.7, arbitrary: { secret: 'SECRET' },
    $current_url: 'https://jaakla.github.io/openmapstack-samples/tallinn-transit/?q=SECRET#coords',
    $session_entry_url: 'https://jaakla.github.io/openmapstack-samples/?address=SECRET',
    $referrer: 'https://search.example/path?search=SECRET',
    $set: { address: 'SECRET' }, $web_vitals_LCP_event: { element: 'SECRET' },
  } });
  assert.equal(event.properties.site, 'tallinn-transit');
  assert.equal(event.properties.status, 'success');
  assert.equal(event.properties.distinct_id, 'anonymous');
  assert.equal(event.properties.$referrer, 'https://search.example/');
  assert.doesNotMatch(JSON.stringify(event), /SECRET|coords|"lat"|"lon"|\$set/);
  assert.equal(config.before_send({ event: '$autocapture', properties: {} }), null);
});

test('web vitals retain numeric metrics without leaking resource and DOM details', () => {
  const { config } = boot();
  const event = config.before_send({ event: '$web_vitals', properties: { $web_vitals_LCP_value: 1250,
    $web_vitals_FCP_value: 300, $web_vitals_CLS_value: 0.1, $web_vitals_INP_value: 42,
    $web_vitals_LCP_event: { url: 'https://example.com/?address=SECRET' } } });
  assert.equal(event.properties.$web_vitals_LCP_value, 1250);
  assert.equal(event.properties.$web_vitals_CLS_value, 0.1);
  assert.doesNotMatch(JSON.stringify(event), /SECRET/);
});

test('readiness is emitted once; offline transitions suppress further captures', () => {
  const { window, values, config } = boot();
  window.omsAnalytics.once('map_ready', { duration_ms: 123 });
  window.omsAnalytics.once('map_ready', { duration_ms: 456 });
  assert.equal(window.posthog.filter(row => row[0] === 'capture' && row[1] === 'map_ready').length, 1);
  values.set('tallinn-mode', 'offline');
  assert.equal(config.before_send({ event: '$pageleave', properties: {} }), null);
});

test('blocked analytics cannot break interactions or grow the SDK queue', () => {
  const { window, scripts } = boot();
  scripts[0].onerror();
  for (let i = 0; i < 100; i++) window.omsAnalytics.track('route_search_completed', { status: 'success' });
  assert.equal(window.posthog.length, 0);
});

test('every allowed event explicitly disables person processing after sanitization', () => {
  const { config } = boot();
  for (const flag of [undefined, true, false]) {
    const properties = flag === undefined ? {} : { $process_person_profile: flag };
    for (const event of ['$pageview', '$pageleave', '$web_vitals', 'map_ready', 'route_search_completed']) {
      assert.equal(config.before_send({ event, properties }).properties.$process_person_profile, false);
    }
  }
});


test('gallery exits send immediately without changing batching of ordinary activity', () => {
  const { window } = boot({site: 'gallery'});
  window.omsAnalytics.track('demo_opened', {target_site: 'tallinn-transit'});
  const options = window.posthog.at(-1)[3];
  assert.equal(options.transport, 'sendBeacon');
  assert.equal(options.send_instantly, true);
  window.omsAnalytics.track('feature_used', {feature: 'stops'});
  assert.equal(window.posthog.at(-1)[3], undefined);
});
