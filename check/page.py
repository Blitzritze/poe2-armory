"""The pages of the app in a browser: with Browser() as b: p = b.open(app); …
Collects errors of the page, counts which code of the page has run (for jsran.py), and looks for what is cut off, unreachable or has no name for a screen reader."""
import hashlib, json, re, time
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parents[1]
COVER = ROOT / ".work/cover/js"
FIT = ROOT / "tests/compare/fit.js"

# What a screen reader and the keyboard get: controls without a name, controls that cannot be reached, pictures without a text
NAMES = """(area) => {
  const out = [], root = area ? document.querySelector(area) : document;
  if (!root) return ['nothing at ' + area];
  const text = e => (e?.innerText || e?.textContent || '').trim();
  for (const e of root.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button], [tabindex]')) {
    if (!e.checkVisibility({ visibilityProperty: true })) continue;
    const by = (e.getAttribute('aria-labelledby') || '').split(' ').map(i => text(document.getElementById(i))).join(' ').trim();
    const name = e.getAttribute('aria-label') || by || [...(e.labels || [])].map(text).join(' ') || (/^(INPUT|SELECT|TEXTAREA)$/.test(e.tagName) ? '' : text(e) || [...e.querySelectorAll('img[alt]')].map(i => i.alt).join(' ')) || e.title || e.placeholder;
    const at = `${e.tagName.toLowerCase()}${e.id ? '#' + e.id : ''}${[...e.classList].slice(0, 2).map(c => '.' + c).join('')}${[...e.attributes].filter(a => a.name.startsWith('data-')).slice(0, 2).map(a => `[${a.name}=${a.value.slice(0, 20)}]`).join('')}`;
    if (!(name || '').trim()) out.push('no name: ' + at);
  }
  for (const e of root.querySelectorAll('[onclick], [data-action], [data-show], [data-tab]')) if (e.checkVisibility() && !/^(BUTTON|A|INPUT|SELECT|SUMMARY|LABEL|OPTION|TEXTAREA)$/.test(e.tagName) && !e.closest('button, a, label, summary') && !e.querySelector('button, a, input') && e.tabIndex < 0) out.push(`only with the mouse: ${e.tagName.toLowerCase()}.${e.className} ${Object.keys(e.dataset).join(',')}`);
  for (const i of root.querySelectorAll('img')) if (i.checkVisibility() && !i.hasAttribute('alt')) out.push('picture without alt: ' + (i.src || '').slice(-60));
  return [...new Set(out)];
}"""
# Sticks out of the window or lies outside of what can be scrolled to
OUTSIDE = """(area) => {
  const out = [], root = document.querySelector(area || 'body');
  if (!root) return ['nothing at ' + area];
  const w = document.documentElement.clientWidth;
  if (document.documentElement.scrollWidth > w + 1) out.push(`the page can be scrolled sideways: ${document.documentElement.scrollWidth} > ${w}`);
  for (const e of root.querySelectorAll('*')) {
    if (!e.checkVisibility({ visibilityProperty: true, opacityProperty: true })) continue;
    const r = e.getBoundingClientRect(); if (r.width < 2 || r.height < 2) continue;
    if (r.right > w + 1.5 || r.left < -1.5) { let p = e.parentElement, ok = false; while (p) { const c = getComputedStyle(p); if (/auto|scroll|hidden|clip/.test(c.overflowX)) { ok = true; break; } p = p.parentElement; } if (!ok) out.push(`outside: ${e.tagName.toLowerCase()}.${String(e.className).slice(0, 40)} “${(e.innerText || '').trim().slice(0, 40)}” ${Math.round(r.left)}–${Math.round(r.right)} of ${w}`); }
    const c = getComputedStyle(e);
    if (e.childElementCount === 0 && (e.innerText || '').trim() && /hidden|clip/.test(c.overflowX) && e.scrollWidth > e.clientWidth + 1 && c.textOverflow !== 'ellipsis') out.push(`cut off: ${e.tagName.toLowerCase()}.${String(e.className).slice(0, 40)} “${e.innerText.trim().slice(0, 50)}”`);
  }
  return [...new Set(out)].slice(0, 30);
}"""


class Browser:
    def __init__(self, cover="page"):
        self.pw = sync_playwright().start()
        self.b = self.pw.chromium.launch(args=["--disable-dev-shm-usage"])
        self.pages, self.errors, self.cover, self.seen = [], [], cover, {}

    def __enter__(self): return self
    def __exit__(self, *_): self.close()

    def open(self, app, path="/", overlay=False, design=None, width=1366, height=900, bridge="", **context):
        """overlay: like in the game, with a stand-in for the bridge to Electron. The page has .errors: everything that went wrong on it"""
        ctx = self.b.new_context(viewport={"width": width, "height": height}, locale="en-GB", timezone_id="Europe/Berlin", permissions=["clipboard-read", "clipboard-write"], accept_downloads=True, **context)
        p = ctx.new_page(); p.set_default_timeout(8000)
        p.errors, p.asked = [], []
        def wrong(t): p.errors.append(t); self.errors.append(t)
        p.on("pageerror", lambda e: wrong(f"page error: {e}\n{(e.stack or '')[:400]}"))
        p.on("console", lambda m: wrong(f"console: {m.text}") if m.type in ("error", "warning") and "Failed to load resource" not in m.text else None)
        p.on("response", lambda r: wrong(f"answer {r.status}: {r.request.method} {r.url.split('/', 3)[-1][:120]}") if r.status >= 400 and not (r.status == 404 and re.search(r"/(icon|image|icons)\b", r.url)) else None)
        p.on("request", lambda r: p.asked.append((r.method, "/" + r.url.split("/", 3)[-1], r.post_data)) if "127.0.0.1" in r.url else wrong(f"another host: {r.url[:120]}"))
        if bridge: p.add_init_script(bridge)
        if design: p.add_init_script(f"localStorage.setItem('armory-design', JSON.stringify({{ theme: '{design}', palette: 'sapphire' }}))")
        p.cdp = ctx.new_cdp_session(p); p.cdp.send("Profiler.enable"); p.cdp.send("Profiler.startPreciseCoverage", {"callCount": True, "detailed": True})
        p.cdp.send("Debugger.enable"); p.sources = {}
        p.cdp.on("Debugger.scriptParsed", lambda e: p.sources.__setitem__(e["scriptId"], e["url"]))
        if overlay: path += ("&" if "?" in path else "?") + "overlay=1"
        p.goto(app.url + path); self.pages.append(p)
        p.wait_for_load_state("load")
        return p

    def take(self, p):
        """Remembers what has run so far. Before the page is loaded again it has to be called, afterwards it is forgotten."""
        try: r = p.cdp.send("Profiler.takePreciseCoverage")["result"]
        except Exception: return  # noqa: BLE001
        for s in r:
            if not (m := re.search(r"/static/([\w./-]+\.(?:js|html))", s["url"])): continue
            known = self.seen.setdefault(m[1], {})
            for f in s["functions"]:
                for i, x in enumerate(f["ranges"]):
                    k = f"{x['startOffset']}-{x['endOffset']}-{i == 0}-{f['functionName']}"
                    known[k] = known.get(k, 0) + x["count"]

    def reload(self, p): self.take(p); p.reload(); p.wait_for_load_state("load")

    def close(self):
        for p in self.pages: self.take(p)
        COVER.mkdir(parents=True, exist_ok=True)
        for name, known in self.seen.items():
            f = COVER / f"{self.cover}--{name.replace('/', '__')}.json"
            before = json.loads(f.read_text()) if f.exists() else {}
            h = hashlib.sha256((ROOT / "_app/static" / name).read_bytes()).hexdigest()[:12] if (ROOT / "_app/static" / name).exists() else ""
            if before.get("hash") == h: known = {k: known.get(k, 0) + before["seen"].get(k, 0) for k in {*known, *before["seen"]}}
            f.write_text(json.dumps({"hash": h, "seen": known}))
        self.b.close(); self.pw.stop()


def fit(p, area=""):
    """Texts that do not fit, measured like layout.py does it"""
    if not p.evaluate("!!window.__fit"): p.add_script_tag(path=str(FIT))
    return [x for x in p.evaluate("a => window.__fit(a)", area)["problems"]]


def look(p, area=None):
    """Everything that is wrong with what is visible now"""
    return [f"{x[0]}: “{x[2]}” by {x[3]} in {x[1]}" for x in fit(p, area or "")] + p.evaluate(OUTSIDE, area or "") + p.evaluate(NAMES, area or "")


def rest(p, ms=250):
    """Waits until nothing is loading any more"""
    end = time.monotonic() + 15
    while time.monotonic() < end:
        n = len(p.asked); p.wait_for_timeout(ms)
        if len(p.asked) == n: return
