"""Random items as the game copies them (Ctrl+Alt+C, English), made from the loaded modifier data. Written from the data and real item texts, not from the code of the app.

    g = Gen(folder with mods.json); g.item(random.Random(1), page="Rings", rarity="Rare", ilvl=60) -> {"text", "page", "class", "base", "mods": [...], "req"}"""
import json, random, re
from pathlib import Path

RANGE = re.compile(r"\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")
ARMOUR = ("Gloves", "Boots", "Helmets", "Body_Armours")
JEWELS = ("Ruby", "Emerald", "Sapphire", "Diamond")
FIRST = "Behemoth Entropy Grim Maelström Doom Victory Vortex Storm Dread Blight Corpse Gale Rune Kraken Hypnotic Plague Raven Onslaught Woe Tempest".split()
SECOND = {"Rings": "Nail Hold Grip Loop Turn Band Coil".split(), "Amulets": "Idol Charm Pendant Locket Talisman".split(), "Belts": "Bind Lash Cord Strap Buckle".split()}
OTHER = "Shroud Vise Corona Post Slippers Nails Edge Bane Song Ward Shell Hide Wrap Crest Fletch Bite".split()
DEF = {"Armour": "Armour", "Evasion Rating": "Evasion", "Energy Shield": "Energy Shield"}


def template(text): return RANGE.sub("#", re.sub(r"(?<![\w#(.-])\d+(?:\.\d+)?(?![\w(])", "#", text))


class Gen:
    def __init__(self, folder):
        d = json.loads((Path(folder) / "mods.json").read_text(encoding="utf-8"))
        self.pages, self.bases, self._tiers = d["pages"], d["bases"], {}

    def cls(self, page):
        if page.split("_")[-1] in JEWELS: return "Jewels"
        for a in ARMOUR:
            if page.startswith(a + "_"): return a.replace("_", " ")
        return page.replace("_", " ")

    def bases_of(self, page):
        if self.cls(page) == "Jewels":
            return [[page.replace("_", " ").replace("Time-Lost ", "Time-Lost "), 1, [], {}, []]]
        for a in ARMOUR:
            if page.startswith(a + "_"):
                want = page[len(a) + 1:].split("_")
                kind = {"str": "Armour", "dex": "Evasion Rating", "int": "Energy Shield"}
                return [b for b in self.bases.get(a, []) if (sorted(b[2]) if b[2] else sorted(k for k, v in kind.items() if v in b[3])) == sorted(want)]
        return self.bases.get(page, [])

    def tier(self, page, mod):
        """1 is the best. A family: the same kind, the same groups, the same words."""
        if page not in self._tiers:
            fam = {}
            for i, m in enumerate(self.pages[page]["normal"]):
                fam.setdefault((m[1], tuple(m[3]), template(m[4])), []).append((m[2], i))
            self._tiers[page] = {i: n for v in fam.values() for n, (_, i) in enumerate(sorted(v, reverse=True), 1)}
        return self._tiers[page].get(self.pages[page]["normal"].index(mod))

    @staticmethod
    def roll(text, rng, where=None):
        """'+(5-8) to Strength' → '+6(5-8) to Strength'. where: 0 the lowest, 1 the highest value."""
        def one(m):
            a, b = m[1], m[2]
            places = max(len(x.partition(".")[2]) for x in (a, b))
            t = rng.random() if where is None else where
            v = float(a) + (float(b) - float(a)) * t
            return f"{v:.{places}f}{m[0]}" if places else f"{round(v)}{m[0]}"
        return [RANGE.sub(one, z) for z in text.split(" / ")]

    def pick_mods(self, page, rng, ilvl, prefixes, suffixes, weighted=False, taken=()):
        p, out, groups = self.pages[page], [], set(taken)
        for kind, n in ((1, prefixes), (2, suffixes)):
            for _ in range(n):
                can = [(m, w) for m, w in zip(p["normal"], p["weights"]) if m[1] == kind and m[2] <= ilvl and not groups & set(m[3]) and m[4]]
                if not can: break
                m = rng.choices([c[0] for c in can], [c[1] or 1 for c in can])[0] if weighted else rng.choice(can)[0]
                groups |= set(m[3]); out.append(m)
        return out

    def item(self, rng, page=None, rarity=None, ilvl=None, base=None, prefixes=None, suffixes=None, sockets=None, corrupted=False, level=None, special=True, note="", where=None):
        while True:
            pg = page or rng.choice([x for x in self.pages if self.bases_of(x)])
            can = [b for b in self.bases_of(pg) if level is None or b[1] <= level]
            if base: can = [b for b in can if b[0] == base]
            if can: break
            if page: raise ValueError(f"no base for {page}")
        b, cl = rng.choice(can), self.cls(pg)
        magic_only = cl in ("Life Flasks", "Mana Flasks", "Charms")
        rar = rarity or rng.choice(["Magic"] if magic_only else ["Normal", "Magic", "Magic", "Rare", "Rare", "Rare", "Rare"])
        il = ilvl or max(b[1], rng.randint(b[1], max(b[1], min(86, b[1] + 25))))
        most = 1 if rar == "Magic" else 2 if cl == "Jewels" else 3
        if rar == "Normal": np = ns = 0
        else:
            np = rng.randint(0, most) if prefixes is None else prefixes
            ns = rng.randint(0 if np else 1, most) if suffixes is None else suffixes
            if rar == "Rare" and prefixes is None and suffixes is None:
                while np + ns < min(4, 2 * most) and rng.random() < .85: np, ns = min(most, np + 1), min(most, ns + 1)
        mods = self.pick_mods(pg, rng, il, np, ns)
        fractured = special and rar == "Rare" and mods and rng.random() < .15 and rng.randrange(len(mods))
        lines, rolled = [], []
        for i, m in enumerate(mods):
            z = self.roll(m[4], rng, where); t = self.tier(pg, m)
            kind = ("Fractured " if fractured is not False and fractured == i and isinstance(fractured, int) and not isinstance(fractured, bool) else "") + ("Prefix" if m[1] == 1 else "Suffix")
            lines += [f'{{ {kind} Modifier "{m[0]}" (Tier: {t}) }}', *z]; rolled.append({"mod": m, "lines": z, "tier": t, "kind": kind})
        prop = self.properties(b[3], [z for r in rolled for z in r["lines"]], cl)
        req = max([b[1]] + [int(m[2] * .8) for m in mods]) if mods else b[1]
        if rar == "Magic":
            pre, suf = next((m[0] for m in mods if m[1] == 1), ""), next((m[0] for m in mods if m[1] == 2), "")
            names = [" ".join(x for x in (pre, b[0], suf) if x)]
        elif rar == "Rare": names = [f"{rng.choice(FIRST)} {rng.choice(SECOND.get(pg, OTHER))}", b[0]]
        else: names = [b[0]]
        attr = "".join(f", {max(8, int(req * 1.6))} {a.title()}" for a in b[2])
        n = sockets if sockets is not None else (rng.choice([0, 0, 1, 2]) if cl in ("Gloves", "Boots", "Helmets", "Body Armours", "Bows", "Staves", "Quarterstaves", "Foci") else 0)
        parts = [[f"Item Class: {cl}", f"Rarity: {rar}", *names], prop, [f"Requires: Level {req}{attr}"] if req > 1 or attr else [], ["Sockets: " + "S " * n] if n else [], [f"Item Level: {il}"],
                 [self.roll(im, rng, where)[0].replace("Grants Skill: ", f"Grants Skill: Level {max(1, il // 4)} ") for im in b[4] if im.startswith("Grants Skill:")],
                 [x for im in b[4] if not im.startswith("Grants Skill:") for x in ("{ Implicit Modifier }", *self.roll(im, rng, where))], lines, ["Corrupted"] if corrupted else [], ["Fractured Item"] if any(r["kind"].startswith("Fr") for r in rolled) else [], [f"Note: {note}"] if note else []]
        return {"text": "\n--------\n".join("\n".join(x) for x in parts if x), "page": pg, "class": cl, "rarity": rar, "base": b, "name": names[0], "ilvl": il, "mods": rolled, "req": req, "sockets": n}

    @staticmethod
    def properties(values, lines, cl):
        """The values above the requirements, with the local modifiers."""
        z = [RANGE.sub("", x) for x in lines]
        num = lambda rx: sum(float(m[1]) for x in z if (m := re.fullmatch(rx, x)))  # noqa: E731
        out = []
        for label, v in values.items():
            if label in DEF:
                w = DEF[label]
                flat = num(rf"\+?([\d.]+) to (?:maximum )?{re.escape(label)}")
                inc = sum(float(m[1]) for x in z if (m := re.fullmatch(r"([\d.]+)% increased ((?:Armour|Evasion|Energy Shield)(?: Rating)?(?:(?:,| and) (?:Armour|Evasion|Energy Shield)(?: Rating)?)*)", x)) and w in m[2])
                new = round((float(v) + flat) * (1 + inc / 100))
                out.append(f"{label}: {new}" + (" (augmented)" if flat or inc else ""))
            elif label == "Physical Damage":
                lo, hi = map(float, re.findall(r"\d+(?:\.\d+)?", v)[:2])
                add = [(float(m[1]), float(m[2])) for x in z if (m := re.fullmatch(r"Adds ([\d.]+) to ([\d.]+) Physical Damage", x))]
                inc = num(r"([\d.]+)% increased Physical Damage")
                lo, hi = ((a + sum(y[i] for y in add)) * (1 + inc / 100) for i, a in enumerate((lo, hi)))
                out.append(f"Physical Damage: {round(lo)}-{round(hi)}" + (" (augmented)" if add or inc else ""))
                for e in ("Fire", "Cold", "Lightning", "Chaos"):
                    el = [(m[1], m[2]) for x in z if (m := re.fullmatch(rf"Adds ([\d.]+) to ([\d.]+) {e} Damage", x))]
                    if el: out.append(f"{e} Damage: {el[0][0]}-{el[0][1]} (augmented)")
            elif label == "Critical Hit Chance":
                add = num(r"\+([\d.]+)% to Critical Hit Chance")
                out.append(f"Critical Hit Chance: {float(v.strip('%')) + add:.2f}%" + (" (augmented)" if add else ""))
            elif label == "Attacks per Second":
                inc = num(r"([\d.]+)% increased Attack Speed")
                out.append(f"Attacks per Second: {float(v) * (1 + inc / 100):.2f}" + (" (augmented)" if inc else ""))
            else: out.append(f"{label}: {v}")
        return out


def currency(name, amount, most=20, cls="Stackable Currency"):
    return f"Item Class: {cls}\nRarity: Currency\n{name}\n--------\nStack Size: {amount}/{most}\n--------\nRight click this item then left click another item to apply it."


if __name__ == "__main__":
    import sys
    g, r = Gen(sys.argv[1]), random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
    for _ in range(3): print(g.item(r)["text"], "\n")
