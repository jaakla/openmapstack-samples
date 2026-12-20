// Recovery for browsers that the old Tallinn liigub worker still controls. Both
// tallinn-transit-recover.html and tallinn-transit/recover.html (the address the
// old app linked to) load this file. URLs resolve from this file, not from the
// page, so both pages find the same old scope.
(async () => {
  const OLD = new URL('tallinn-transit/', document.currentScript.src).href, NEW = new URL('/tallinn-transit/', OLD).href;
  // As sw.js does on install: keep the old worker and its offline pack until the new address answers.
  let answers = false;
  try { answers = (await fetch(NEW, { cache: 'no-store' })).ok; } catch { /* offline or blocked */ }
  if (!answers) {
    document.getElementById('status').textContent = 'Uus aadress pole praegu kättesaadav. Vana rakendus ja selle salvestatud andmed jäid alles. Proovi hiljem uuesti.';
    return;
  }
  try {
    for (const registration of await navigator.serviceWorker?.getRegistrations() || []) if (registration.scope === OLD) await registration.unregister();
  } finally { location.replace(NEW + '?online=1'); }
})();
