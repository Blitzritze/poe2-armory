"""selfcheck.py: plants a mistake of every kind that app.py and page.py should find. Ends with 1 if one is not found."""
import sys
from app import App, AppError, Report
from page import Browser, look, rest
PLANTS = {
    "no name": ("document.querySelector('main').insertAdjacentHTML('afterbegin', '<button class=\"planted\"></button>')", "no name: button.planted"),
    "only with the mouse": ("document.querySelector('main').insertAdjacentHTML('afterbegin', '<div class=\"planted\" data-action=\"x\">click me</div>')", "only with the mouse: div.planted"),
    "picture without a text": ("document.querySelector('main').insertAdjacentHTML('afterbegin', '<img class=\"planted\" src=\"/static/x.png\" width=20 height=20>')", "picture without alt"),
    "outside": ("document.body.insertAdjacentHTML('beforeend', '<div class=\"planted\" style=\"position:absolute;left:1300px;width:300px\">too far to the right</div>')", "outside: div.planted"),
    "cut off": ("document.querySelector('main').insertAdjacentHTML('afterbegin', '<div class=\"planted\" style=\"width:40px;overflow:hidden;white-space:nowrap\">a text that is much too long</div>')", "cut off"),
    "on top of each other": ("document.querySelector('main').insertAdjacentHTML('afterbegin', '<div class=\"planted\" style=\"position:relative;height:20px\"><span style=\"position:absolute;left:0\">one text here</span><span style=\"position:absolute;left:4px\">another text here</span></div>')", "overlaps"),
}
r = Report("selfcheck")
with App("selfcheck") as a, Browser("selfcheck") as b:
    p = b.open(a); rest(p)
    r(not look(p), "the page is clean before", look(p))
    for name, (code, expected) in PLANTS.items():
        p.evaluate(code); found = look(p)
        r(any(expected in x for x in found), f"planted and not found: {name}", found)
        p.evaluate("document.querySelectorAll('.planted').forEach(e => e.remove())")
    for name, code, expected in (("page error", "setTimeout(() => { throw new Error('planted') }, 0)", "page error: "), ("console", "console.error('planted')", "console: planted"),
                                 ("answer 404", "fetch('/api/planted')", "answer 404"), ("another host", "fetch('https://example.invalid/planted').catch(() => 0)", "another host")):
        p.errors.clear(); p.evaluate(f"() => {{ {code}; }}"); rest(p)
        r(any(expected in x for x in p.errors), f"planted and not found: {name}", p.errors)
    # the coverage: a function counts as run only after it has run
    b.take(p); key = lambda: sum(n for k, n in b.seen.get("theme.js", {}).items() if k.endswith("-True-planted"))  # noqa: E731
    r(b.seen.get("setup.js") and any(k.endswith("setupState") and n for k, n in b.seen["setup.js"].items()), "setupState has run")
    r(not any(k.endswith("-True-deleteCharacter") and n for k, n in b.seen["setup.js"].items()), "deleteCharacter has not run yet")
    p.evaluate("() => { deleteCharacter(); }"); rest(p); b.take(p)
    r(any(k.endswith("-True-deleteCharacter") and n for k, n in b.seen["setup.js"].items()), "deleteCharacter has run now")
    # the app itself: an error of the server is seen, a refused request as well
    r.refused(lambda: a.post("/api/setup", {"action": "nonsense"}), "unknown action", "Unknown action")
    try: a.post("/api/setup", {"action": "character", "name": "x"}, headers={"X-Token": "wrong"}); r(False, "a wrong token is accepted")
    except AppError as e: r(e.code == 403, f"wrong token: {e}")
    r.equal(a.run("1 + 1"), 2, "control socket")
    try: a.run("1 / 0"); r(False, "an error in the app is not reported")
    except RuntimeError as e: r("ZeroDivisionError" in str(e), "error of the control socket")
    a.copy("Item Class: Rings\nRarity: Rare\nDoom Hold\nSapphire Ring\n--------\nItem Level: 20\n--------\n+24 to maximum Life")
    r("Doom Hold" in a.file("drops.txt"), "a copied item arrives")
    a.game(": Briarwen (Druid) is now level 77"); r.equal(a.get("/api/state")["char"]["level"], 77, "a line of the game log arrives")
sys.exit(r.end())
