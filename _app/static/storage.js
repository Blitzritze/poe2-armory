'use strict';
// A browser can refuse to store anything, for example with all cookies blocked. Then every use of localStorage and sessionStorage fails: the design could not be changed, and
// the introduction and the setup did not start. This stand-in behaves like them, nothing else has to know about it. It is the first script in the head of every page.
// What it keeps is there until the tab is closed: it lies in window.name, which stays when the page is loaded again. A window the page opens uses the same one.
(() => {
  const NAMES = ['localStorage', 'sessionStorage'], real = {};
  const broken = NAMES.filter(name => {
    try {
      real[name] = window[name];
      real[name].setItem('armory-test', '1'); real[name].removeItem('armory-test');
      return false;
    } catch { return true; }
  });
  if (!broken.length) return;
  let kept = null;
  try { kept = window.opener?.armoryKept; } catch { /* a page from somewhere else */ }
  if (!kept) {
    let data = {};
    try { data = JSON.parse(window.name).armory || {}; } catch { /* nothing kept yet */ }
    kept = { data, windows: new Set(), save: () => { window.name = JSON.stringify({ armory: data }); } };
  }
  window.armoryKept = kept;
  kept.windows.add(window);
  for (const name of broken) {
    const own = kept.data[name] ??= {}, has = k => Object.hasOwn(own, k);
    const before = k => { try { return real[name].getItem(k); } catch { return null; } };  // a storage that is only full can still be read
    const put = (key, value) => {  // null: remove
      const oldValue = has(key) ? own[key] : before(key);
      own[key] = value;
      kept.save();
      if (name === 'localStorage' && value !== oldValue) for (const w of kept.windows) if (w !== window && !w.closed) w.dispatchEvent(new w.StorageEvent('storage', { key, oldValue, newValue: value }));
    };
    const value = {
      getItem: k => (has(k) ? own[k] : before(k)),
      setItem: (k, x) => put(String(k), String(x)),
      removeItem: k => put(String(k), null),
    };
    Object.defineProperty(window, name, { configurable: true, value });
  }
})();
