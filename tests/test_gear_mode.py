"""Gear mode: copied items replace the ones that are worn. And the tiers of an item that only has values. Items and tables are made up."""
import contextlib
import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_app"))
sys.dont_write_bytecode = True
import gamedata  # noqa: E402
import poeitem  # noqa: E402
import server  # noqa: E402


def item(name: str, class_: str = "Rings", base: str = "Topaz Ring", more: str = "") -> str:
    return f'Item Class: {class_}\r\nRarity: Rare\r\n{name}\r\n{base}\r\n--------\r\nItem Level: 40\r\n--------\r\n{{ Prefix Modifier "Hale" (Tier: 9) — Life }}\r\n+20(15-24) to maximum Life{more}'


class GearMode(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "tests" / "demo" / "Briarwen", self.dir / "A")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.addCleanup(setattr, server, "C", server.C)
        server.C = server.Paths(self.dir / "A")
        for name in ("beep", "show_card"):
            p = mock.patch.object(server, name, lambda *a, **k: None)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(server.gear_mode, False)
        for slot in poeitem.WORN_SLOTS:
            server.set_slot(slot, "")
        server.set_slot("ring1", item("Old One"))
        server.set_slot("ring2", item("Old Two"))
        server.gear_mode(True)

    @contextlib.contextmanager
    def page(self):
        """What the page sends when you click."""
        web = server.SingleServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()

        def post(path: str, data: dict) -> None:
            request = urllib.request.Request(f"http://127.0.0.1:{web.server_address[1]}/api/{path}", json.dumps(data).encode(), {"X-Token": server.TOKEN})
            urllib.request.urlopen(request, timeout=10).close()
        with mock.patch.dict(server.STATUS, port=web.server_address[1]), mock.patch.object(server, "OFFLINE", True):
            try:
                yield post
            finally:
                web.shutdown()
                web.server_close()

    def copy(self, text: str) -> str:
        server.take_item(poeitem.parse(text), text)
        return server.STATUS["last"]["target"]

    def worn(self) -> dict:
        return {s: i["name"] for s, i in server.read_gear()[0].items() if i}

    def archive(self) -> str:
        f = server.archive_file()
        return f.read_text(encoding="utf-8") if f.exists() else ""

    def small_tree(self) -> None:
        """Only what the app looks up for the ring. The real tree is loaded from the network, so it is not there on GitHub."""
        class Nodes(dict):
            def __missing__(self, k):
                return {"n": k, "t": "small"}
        nodes = Nodes({"34785": {"n": "Unfurled Finger", "t": "notable", "s": ["+1 Ring Slot"]}})
        for p in (mock.patch.object(server.tree, "there", lambda: True), mock.patch.object(server.tree, "compact", lambda load=True: {"nodes": nodes, "edges": [], "classes": []}),
                  mock.patch.dict(server._ALLOCATED, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def third_ring(self, there: bool) -> None:
        """Allocates the notable “Unfurled Finger” (+1 Ring Slot), or takes it back."""
        t = server.tree.read(server.C.tree)
        t["current"]["nodes"] = {k: n for k, n in t["current"]["nodes"].items() if k != "34785"} | ({"34785": "main"} if there else {})
        server.write_json(server.C.tree, t)
        server._ALLOCATED.clear()  # both can be saved within the same moment here

    def test_the_third_ring(self):
        """The app had no place for it, although one notable gives a third ring slot."""
        self.small_tree()
        life = lambda: poeitem.total(server.read_gear()[0]).get("life")  # noqa: E731
        self.assertEqual(poeitem.ring_slots(), ["ring1", "ring2"])
        self.third_ring(True)
        new = item("New Three")
        self.assertEqual([v["slot"] for v in poeitem.compare(poeitem.parse(new), server.read_gear()[0], server.read_char())["variants"]], ["ring1", "ring2", "ring3"])
        self.assertEqual((server.state()["equip"].get("ring3"), life()), (None, 40))
        self.assertEqual(self.copy(new), "Gear: Ring 3")
        self.assertEqual((self.worn()["ring3"], life(), "ring3" in server.pob_gear()), ("New Three", 60, True))
        self.assertIn("## Ring 3\nItem Class: Rings", server.context(server.state(), ("gear",)))
        self.third_ring(False)
        self.assertEqual((self.worn().get("ring3"), life(), "ring3" in server.pob_gear()), (None, 40, False), "without the notable it does not count")
        self.assertNotIn("Ring 3", server.context(server.state(), ("gear",)))
        self.assertIn("passive that gives it", server.no_place(poeitem.parse(new), "ring3"))
        self.third_ring(True)
        self.assertEqual((self.worn()["ring3"], server.no_place(poeitem.parse(new), "ring3")), ("New Three", ""), "nothing is lost")

    def test_a_ring_that_was_in_the_third_slot(self):
        self.small_tree()
        self.third_ring(True)
        self.copy(item("New Three"))
        self.third_ring(False)
        server.gear_mode(True)
        self.assertIn("Ring 1", self.copy(item("New Three")), "it goes to another finger, and is not “already recorded”")

    def test_replaces_and_keeps_the_old_one(self):
        server.set_slot("gloves", item("Old Grip", "Gloves", "Mitts"))
        self.assertEqual(self.copy(item("New Grip", "Gloves", "Mitts")), "Gear: Gloves (instead of Old Grip)")
        self.assertEqual(self.worn()["gloves"], "New Grip")
        self.assertIn("Old Grip", self.archive())
        self.assertEqual(server.read_drops(), [], "not in the loot as well")
        self.assertEqual(self.copy(item("New Grip", "Gloves", "Mitts")), "already recorded")
        server.undo_gear()
        self.assertEqual((self.worn()["gloves"], self.archive()), ("Old Grip", ""))
        with self.assertRaisesRegex(RuntimeError, "nothing to undo"):
            server.undo_gear()

    def test_both_rings_in_any_order(self):
        """You wear Old Two and a new ring. Whichever you copy first, these two are worn at the end."""
        for first, second in (("Old Two", "New"), ("New", "Old Two"), ("New", "Newer")):
            with self.subTest(first=first):
                server.set_slots({"ring1": item("Old One"), "ring2": item("Old Two")})
                server.gear_mode(True)
                self.copy(item(first))
                self.copy(item(second))
                self.assertEqual({self.worn()["ring1"], self.worn()["ring2"]}, {first, second})

    def test_the_other_ring(self):
        self.copy(item("New"))
        self.assertEqual((self.worn()["ring1"], [x["slot"] for x in server.STATUS["gear_last"]["others"]]), ("New", ["ring2"]))
        with self.assertRaisesRegex(RuntimeError, "Unknown slot"):
            server.undo_gear("helmet")
        server.undo_gear("ring2")
        self.assertEqual((self.worn()["ring1"], self.worn()["ring2"]), ("Old One", "New"))
        self.assertIn("Old Two", self.archive())
        self.assertNotIn("Old One", self.archive())

    def test_a_better_text_of_the_same_item(self):
        """An item from an export code has no tiers. The copy from the game replaces it without a trace in the archive."""
        server.set_slot("ring2", "Item Class: Rings\nRarity: Rare\nMaelstrom Nail\nTopaz Ring\n--------\nItem Level: 40\n--------\n{ Prefix Modifier }\n+20 to maximum Life")
        self.assertEqual(self.copy(item("Maelström Nail")), "Gear: Ring 2")
        self.assertEqual((self.worn()["ring1"], self.worn()["ring2"], self.archive()), ("Old One", "Maelström Nail", ""))
        self.assertIsNone(server.STATUS["gear_last"]["old"])

    def test_two_handed(self):
        server.set_slots({"weapon": item("Old Wand", "Wands", "Withered Wand"), "offhand": item("Old Focus", "Foci", "Twig Focus")})
        self.copy(item("New Staff", "Staves", "Ashen Staff"))
        self.assertEqual({k: v for k, v in self.worn().items() if "ring" not in k}, {"weapon": "New Staff"})
        self.assertTrue("Old Wand" in self.archive() and "Old Focus" in self.archive())
        server.undo_gear()
        self.assertEqual({k: v for k, v in self.worn().items() if "ring" not in k}, {"weapon": "Old Wand", "offhand": "Old Focus"})

    def test_weapons(self):
        """Weapons go to the chosen set and nowhere else, also if they are of another kind or the other set is empty."""
        server.set_slot("weapon", item("Old Wand", "Wands", "Withered Wand"))
        mace = lambda name: item(name, "One Hand Maces", "Slim Mace")  # noqa: E731
        self.assertEqual(self.copy(mace("New Mace")), "Gear: Weapon (instead of Old Wand)")
        self.assertNotIn("weapon2", [x["slot"] for x in server.STATUS["gear_last"]["others"]])
        server.gear_mode(True, weapon_set=2)
        self.assertEqual(self.copy(mace("Second")), "Gear: Weapon (set 2)")
        self.assertEqual((self.worn()["weapon"], self.worn()["weapon2"]), ("New Mace", "Second"))
        self.assertEqual(self.copy(item("Grip", "Gloves", "Mitts")), "Gear: Gloves", "everything else is worn in both sets")

    def test_a_shield_before_the_new_weapon(self):
        """Set 2 still has the old staff. Its new focus must not replace the shield of set 1."""
        server.set_slots({"weapon": item("Old Wand", "Wands", "Withered Wand"), "offhand": item("Good Shield", "Shields", "Tower Shield"), "weapon2": item("Old Staff", "Staves", "Ashen Staff")})
        server.gear_mode(True, weapon_set=2)
        self.assertEqual(self.copy(item("New Focus", "Foci", "Twig Focus")), "Gear: Offhand (set 2)")
        self.copy(item("New Wand", "Wands", "Withered Wand"))
        self.assertEqual({k: v for k, v in self.worn().items() if "ring" not in k}, {"weapon": "Old Wand", "offhand": "Good Shield", "weapon2": "New Wand", "offhand2": "New Focus"})

    def test_one_weapon_in_both_sets(self):
        staff = item("Staff", "Staves", "Ashen Staff")
        self.copy(staff)
        server.gear_mode(True, weapon_set=2)
        self.assertEqual(self.copy(staff), "Gear: Weapon (set 2)")
        self.assertEqual(server.read_gear()[1]["weapon2"], poeitem.SAME)
        self.assertEqual((self.copy(staff), self.archive()), ("already recorded", ""))
        server.gear_mode(True)
        self.copy(item("Better Staff", "Staves", "Ashen Staff"))
        self.assertEqual((self.worn()["weapon"], self.worn()["weapon2"]), ("Better Staff", "Staff"), "set 2 keeps the old one")

    def both_sets(self, offhand: str, **more) -> None:
        """One weapon and one offhand for both sets."""
        server.set_slots({"weapon": item("Old", "Bows", "Crude Bow") if "Quiver" in offhand else item("Old", "Wands", "Withered Wand"), "offhand": offhand,
                          "weapon2": poeitem.SAME, "offhand2": poeitem.SAME, **more})

    def hands(self) -> dict:
        return {s: n for s, n in self.worn().items() if s.startswith(("weapon", "offhand"))}

    def test_an_offhand_both_sets_use(self):
        """Set 1 gets a two-handed weapon. The offhand was gone from set 2 as well."""
        staff, everything = item("Staff", "Staves", "Ashen Staff"), {"weapon": "Staff", "weapon2": "Old", "offhand2": "Other"}
        for offhand in (item("Other", "Shields", "Tower Shield"), item("Other", "Foci", "Twig Focus"), item("Other", "Quivers", "Broadhead Quiver")):
            with self.subTest(offhand.split("\r\n")[0]):
                self.both_sets(offhand)
                server.gear_mode(True)
                self.copy(staff)
                self.assertEqual((self.hands(), self.archive()), (everything, ""))
                server.undo_gear()
                self.assertEqual((self.hands(), server.read_gear()[1]["offhand2"]), (dict.fromkeys(("weapon", "weapon2"), "Old") | dict.fromkeys(("offhand", "offhand2"), "Other"), poeitem.SAME))
                server.gear_mode(True, weapon_set=2)
                self.copy(staff)
                self.assertEqual((self.hands(), self.archive()), ({"weapon": "Old", "offhand": "Other", "weapon2": "Staff"}, ""), "the other way round")

    def test_equip_with_two_sets(self):
        """“Equip” in the loot tab and in Kept: only what no set wears any more goes to the archive."""
        shield, staff = item("Other", "Shields", "Tower Shield"), item("Staff", "Staves", "Ashen Staff")
        with self.page() as post:
            for from_ in ("drops/equip", "kept"):
                for slot, now in (("weapon", {"weapon": "Staff", "weapon2": "Old", "offhand2": "Other"}), ("weapon2", {"weapon": "Old", "offhand": "Other", "weapon2": "Staff"})):
                    with self.subTest(from_, slot=slot):
                        self.both_sets(shield)
                        server.archive_file().unlink(missing_ok=True)
                        server.write_kept([{"id": "k", "time": "2026-12-20 10:00:00", "text": staff, "reason": ""}] if from_ == "kept" else [])
                        if from_ == "drops/equip":
                            server.gear_mode(False)
                            self.copy(staff)
                        post(from_, {"id": "k" if from_ == "kept" else server.read_drops()[0]["id"], "action": "equip", "slot": slot, "keep_old": True})
                        self.assertEqual(self.hands(), now)
                        self.assertNotIn("taken off", self.archive())
                        self.assertEqual(server.read_kept(), [], "set 2 wears it, so it is not in the stash")
                        post("drops/equip" if from_ == "drops/equip" else "kept", {"id": self.another(from_), "action": "equip", "slot": "weapon2" if slot == "weapon" else "weapon"})
                        self.assertEqual((self.archive().count("taken off"), self.hands()), (2, {"weapon": "Staff" if slot == "weapon" else "Second", "weapon2": "Second" if slot == "weapon" else "Staff"}), "now nobody wears them")

    def another(self, from_: str) -> str:
        text = item("Second", "Staves", "Ashen Staff")
        if from_ == "kept":
            server.write_kept([{"id": "k2", "time": "2026-12-20 10:00:00", "text": text, "reason": ""}])
            return "k2"
        self.copy(text)
        return next(e["id"] for e in server.read_drops() if "Second" in e["text"])

    def test_a_kept_item_that_is_worn_now(self):
        """It stayed on the list of kept items."""
        self.addCleanup(server.write_kept, [])
        kept = [{"id": "a", "time": "2026-12-20 10:00:00", "text": server.same_text(item("New")), "reason": "good"}, {"id": "b", "time": "2026-12-20 10:00:00", "text": server.same_text(item("Another")), "reason": ""}]
        for copied in (item("New"), item("New", more="\r\n{ Suffix Modifier }\r\n+9 to Strength")):  # as it was kept, or with something crafted on it
            server.set_slots({"ring1": item("Old One"), "ring2": item("Old Two")})
            server.gear_mode(True)
            server.write_kept(kept)
            self.copy(copied)
            self.assertEqual([a["id"] for a in server.read_kept()], ["b"])
            server.undo_gear("ring2")
            self.assertEqual([a["id"] for a in server.read_kept()], ["b"])
            server.undo_gear()
            self.assertEqual(sorted(server.read_kept(), key=lambda a: a["id"]), kept, "it is not worn after all")

    def test_a_ring_that_was_crafted(self):
        """It went into the other slot, and the ring there to the archive."""
        better = lambda name: item(name, more="\r\n{ Suffix Modifier }\r\n+9 to Strength")  # noqa: E731
        for slot, name in (("ring1", "Old One"), ("ring2", "Old Two")):
            for again in ("", "\r\n{ Suffix Modifier }\r\n+5 to Dexterity"):
                self.assertEqual(self.copy(better(name) + again), f"Gear: {poeitem.SLOT_LABEL[slot]}")
                self.assertEqual((self.worn(), self.archive()), ({"ring1": "Old One", "ring2": "Old Two"}, ""))
        server.set_slot("ring1", item("Old Two"))
        server.gear_mode(True)
        self.assertEqual(self.copy(better("Old Two")), "Gear: Ring 1 (instead of Old Two)", "both fit: it says what it has done")
        self.assertEqual([x["slot"] for x in server.STATUS["gear_last"]["others"]], ["ring2"])

    def test_a_weapon_of_both_sets_that_was_crafted(self):
        self.both_sets(item("Other", "Foci", "Twig Focus"))
        server.gear_mode(True, weapon_set=2)
        self.copy(item("Old", "Wands", "Withered Wand", "\r\n{ Suffix Modifier }\r\n+9 to Strength"))
        gear, raw = server.read_gear()
        self.assertEqual((raw["weapon2"], "+9 to Strength" in gear["weapon"]["text"], self.archive()), (poeitem.SAME, True, ""))

    def test_two_weapons_of_the_same_kind(self):
        server.set_slots({"weapon": item("Old Left", "One Hand Maces", "Slim Mace"), "offhand": item("Old Right", "One Hand Maces", "Slim Mace")})
        for name in ("New Left", "New Right"):
            self.copy(item(name, "One Hand Maces", "Slim Mace"))
        self.assertEqual((self.worn()["weapon"], self.worn()["offhand"]), ("New Left", "New Right"))

    def test_what_nobody_wears(self):
        self.copy(item("For Sale", more="\r\n--------\r\nNote: ~b/o 1 exalted"))
        self.copy("Item Class: Stackable Currency\r\nRarity: Currency\r\nExalted Orb\r\n--------\r\nStack Size: 7/20")
        self.assertEqual((self.worn(), len(server.read_drops())), ({"ring1": "Old One", "ring2": "Old Two"}, 2))

    def test_another_mode_ends_it(self):
        """With “Record supports” of a skill both were on, and a belt you found replaced the one you wear."""
        with self.page() as post:
            for path, data in (("vendor/mode", {"on": True}), ("keep/mode", {"on": True}), ("stash/mode", {"on": True}), ("skills/mode", {"on": True}), ("skills", {"action": "target", "id": "weapon"})):
                with self.subTest(path):
                    server.gear_mode(True)
                    post(path, data)
                    self.assertFalse(server.STATUS["gear_mode"])

    def test_recorded_skills_in_the_history(self):
        """Another character got them into its history, and “Overwrite gear” ended Gem mode without a word about them."""
        gem = "Item Class: Skill Gems\r\nRarity: Gem\r\n{}\r\n--------\r\nSpell\r\nLevel: 5"
        shutil.copytree(self.dir / "A", self.dir / "B")
        server.characters.write_index(self.dir, {"active": "A", "profiles": [{"folder": n} for n in "AB"]})
        said = lambda: [[z.split("recorded: ")[1] for z in server.read(self.dir / n / "history.md").splitlines() if "Skills recorded" in z] for n in "AB"]  # noqa: E731
        with mock.patch.object(server, "BASE", self.dir), self.page() as post:
            for name, path, data in (("Spark", "skills/mode", {"on": False}), ("Comet", "gear/mode", {"on": True}), ("Arc", "profiles", {"action": "switch", "folder": "B"}), ("Orb", "skills/mode", {"on": False})):
                post("skills/mode", {"on": True})
                self.copy(gem.format(name))
                post(path, data)
                self.assertFalse(server.STATUS["gem_mode"])
        self.assertEqual(said(), [["Arc", "Comet", "Spark"], ["Orb"]])

    def test_every_skill_of_an_item_has_its_supports(self):
        """There was only a line for the first skill of the weapon in the first set. The one of a sceptre, a shield, an amulet or the second set had no place, and its supports went to a gem or nowhere."""
        support, giving = "Item Class: Support Gems\r\nRarity: Gem\r\n{}\r\n--------\r\nSpell", lambda cl, *skills: "\n".join([f"Item Class: {cl}", "Rarity: Rare", f"Own {cl}", "Base", "--------", *(f"Grants Skill: {s}" for s in skills)])
        old = {"weapon": {"supports": [{"name": "Heft", "text": support.format("Heft"), "recorded": "2026-12-01"}]}, "skills": [{"id": "a1", "name": "Spark", "text": "", "supports": []}]}
        server.write_json(server.C.skills, old)
        lines = lambda: {g["name"]: (g["id"], g["from"], [s["name"] for s in g["supports"]]) for g in server.skills_answer()["groups"]}  # noqa: E731
        wear = lambda **gear: server.C.gear.write_text("\n\n".join(f"{next(k for k, v in server.SLOT_HEADERS.items() if v == s)}:\n{t}" for s, t in gear.items()), encoding="utf-8")  # noqa: E731
        wear(ring1=giving("Rings"))
        self.assertEqual(lines(), {"Punch": ("weapon", "Weapon", ["Heft"]), "Spark": ("a1", "", [])})
        staff, bow = giving("Staves", "Level 7 Crushing Earth", "Level 9 Firebolt"), giving("Bows")
        wear(weapon=staff, weapon2=bow, offhand2=giving("Quivers"), amulet=giving("Amulets", "Level 11 Blink", "Level 9 Firebolt"))
        self.assertEqual(lines(), {"Crushing Earth": ("weapon", "Weapon", ["Heft"]), "Firebolt": ("item:Firebolt", "Weapon", []), "Basic attack (Own Bows)": ("item:Basic attack (Own Bows)", "Weapon (set 2)", []),
                                   "Blink": ("item:Blink", "Amulet", []), "Spark": ("a1", "", [])}, "each once, and what an earlier version has stored is still there")
        with self.page() as post:
            for id_, gems in (("item:Blink", ("Swift I", "Far")), ("weapon", ("Zenith I",))):
                post("skills", {"action": "target", "id": id_})
                for g in gems:
                    self.copy(support.format(g))
            self.assertEqual([lines()[n][2] for n in ("Crushing Earth", "Blink", "Firebolt", "Spark")], [["Zenith I"], ["Swift I", "Far"], [], []])
            post("skills", {"action": "remove_support", "id": "item:Blink", "name": "Far"})
            self.assertEqual(lines()["Blink"][2], ["Swift I"])
            for wrong in ({"action": "target", "id": "item:Gone"}, {"action": "delete", "id": "item:Blink"}):
                with self.assertRaises(urllib.error.HTTPError) as e:
                    post("skills", wrong)
                e.exception.close()
        self.assertEqual(set(server.own_gems()[1]), {"Zenith I", "Swift I"})
        wear(weapon=bow, weapon2=staff)
        self.assertEqual([lines()[n][:1] + lines()[n][2:] for n in ("Basic attack (Own Bows)", "Crushing Earth")], [("item:Basic attack (Own Bows)", []), ("weapon", ["Zenith I"])], "the supports stay with their skill")
        wear(weapon2=bow)
        self.assertEqual(list(lines()), ["Basic attack (Own Bows)", "Spark"], "nobody fights with bare hands who has a bow in the other set")
        self.assertEqual(server.read_skills()["items"]["Blink"]["supports"][0]["name"], "Swift I", "it is kept until the amulet is worn again")
        self.assertIn("## Skill of an item (Weapon (set 2)): Basic attack (Own Bows)", server.skills_text(server.state()))

    def test_supports_after_a_full_disk(self):
        """The first support after a skill takes the place of the old ones. On a full disk it was not saved, and copied once more it stood next to them: more supports than the skill has sockets."""
        skill, support = ("Item Class: {}\r\nRarity: Gem\r\n{}\r\n--------\r\nSpell\r\nLevel: 5".format(kind, "{}") for kind in ("Skill Gems", "Support Gems"))
        mine = lambda: [x["name"] for s in server.read_skills()["skills"] if s["name"] == "Spark" for x in s["supports"]]  # noqa: E731
        with self.page() as post:
            post("skills/mode", {"on": True})
            for text in (skill.format("Spark"), support.format("Heft"), support.format("Unleash"), skill.format("Spark")):
                self.copy(text)
            with mock.patch.object(server, "write_json", side_effect=OSError(28, "No space left on device")):
                self.copy(support.format("Zenith I"))
            self.assertEqual((server.STATUS["note"]["title"], mine()), ("Item not saved", ["Heft", "Unleash"]))
            self.copy(support.format("Zenith I"))
            self.copy(support.format("Heft"))
            self.assertEqual(mine(), ["Zenith I", "Heft"])

    def test_off(self):
        server.gear_mode(False)
        self.copy(item("Loot"))
        self.assertEqual((self.worn()["ring1"], len(server.read_drops()), server.STATUS.get("gear_last")), ("Old One", 1, None))


PAGE = {"Rings": {"normal": [["Hale", 1, 1, ["Life"], "+(10-19) to maximum Life"], ["Healthy", 1, 6, ["Life"], "+(20-29) to maximum Life"], ["Stout", 1, 90, ["Life"], "+(20-60) to maximum Life"],
                             ["Heavy", 1, 1, ["Phys"], "(40-49)% increased Physical Damage"], ["Mixed", 1, 1, ["PhysAcc"], "(20-24)% increased Physical Damage / +(11-46) to Accuracy Rating"],
                             ["Exact", 1, 1, ["Acc"], "+(11-32) to Accuracy Rating"], ["Studded", 1, 1, ["Armour"], "+(20-29) to Armour"], ["of Heat", 2, 1, ["Fire"], "+(6-10)% to Fire Resistance"], ["of Coal", 2, 12, ["Fire"], "+(11-15)% to Fire Resistance"]],
                   "essence": [["Lesser Essence of Ice", 2, 1, ["Fire"], "+(6-10)% to Fire Resistance"], ["Essence of Stone", 1, 1, ["Armour"], "+(12-30) to Armour"]],
                   "desecrated": [["of Kurgal", 2, 65, ["Fire"], "+(6-10)% to Fire Resistance"]]}}


class Tiers(unittest.TestCase):
    def setUp(self):
        gamedata._CACHE["index"].clear()
        for p in (mock.patch.object(gamedata, "data", lambda: {"pages": PAGE}), mock.patch.dict(gamedata._CACHE, {"data": {"pages": PAGE}}), mock.patch.object(gamedata, "page_for", lambda i: "Rings")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(gamedata._CACHE["index"].clear)

    def rows(self, *lines: str, more: str = "", level: int = 40) -> list[str]:
        text = f"Item Class: Rings\nRarity: Rare\nLoop\nTopaz Ring\n--------\n{more}Item Level: {level}\n--------\n" + "\n".join(lines)
        out = gamedata.with_tiers(text)
        self.assertEqual(sorted(poeitem.clean(z) for z in out.split("\n") if not z.startswith("{")), sorted(poeitem.clean(z) for z in text.split("\n") if not z.startswith("{")), "no line is lost")
        return out.split("--------\n")[-1].split("\n")

    def test_like_a_copy_from_the_game(self):
        self.assertEqual(self.rows("{ Prefix Modifier }", "+22 to maximum Life", "{ Fractured Suffix Modifier }", "+12% to Fire Resistance"),
                         ['{ Prefix Modifier "Healthy" (Tier: 2) }', "+22(20-29) to maximum Life", '{ Fractured Suffix Modifier "of Coal" (Tier: 1) }', "+12(11-15)% to Fire Resistance"])

    def test_two_lines_of_one_modifier(self):
        """20 % is only possible with the mixed one, so one of the two lines with Accuracy belongs to it. If both could, nothing is said about them."""
        r = self.rows("{ Prefix Modifier }", "+20 to Accuracy Rating", "{ Prefix Modifier }", "20% increased Physical Damage", "{ Prefix Modifier }", "+40 to Accuracy Rating")
        self.assertIn('{ Prefix Modifier "Mixed" (Tier: 1) }\n20(20-24)% increased Physical Damage\n+40(11-46) to Accuracy Rating', "\n".join(r))
        self.assertIn('{ Prefix Modifier "Exact" (Tier: 1) }\n+20(11-32) to Accuracy Rating', "\n".join(r))
        r = self.rows("{ Prefix Modifier }", "+20 to Accuracy Rating", "{ Prefix Modifier }", "20% increased Physical Damage", "{ Prefix Modifier }", "+30 to Accuracy Rating")
        self.assertNotIn("Tier", "\n".join(r))

    def test_a_base_that_allows_more_than_three(self):
        """“+1 Prefix Modifier allowed”: with four of them nothing explained the item, and none of its modifiers got a tier."""
        four = ("{ Prefix Modifier }", "+22 to maximum Life", "{ Prefix Modifier }", "45% increased Physical Damage", "{ Prefix Modifier }", "+15 to Accuracy Rating", "{ Prefix Modifier }", "+25 to Armour")
        dusk = "{ Implicit Modifier }\n+1 Prefix Modifier allowed\n{ Implicit Modifier }\n-1 Suffix Modifier allowed\n--------\n"
        self.assertEqual(self.rows(*four, more=dusk), ['{ Prefix Modifier "Healthy" (Tier: 2) }', "+22(20-29) to maximum Life", '{ Prefix Modifier "Heavy" (Tier: 1) }', "45(40-49)% increased Physical Damage",
                                                       '{ Prefix Modifier "Exact" (Tier: 1) }', "+15(11-32) to Accuracy Rating", "{ Prefix Modifier }", "+25 to Armour"], "the last one can be from the essence")

    def test_fractured_modifiers_can_be_better(self):
        """A real ring with item level 20 has a fractured modifier that needs level 24."""
        self.assertEqual(self.rows("{ Fractured Suffix Modifier }", "+12% to Fire Resistance", level=5)[0], '{ Fractured Suffix Modifier "of Coal" (Tier: 1) }')
        self.assertNotIn("Tier", "\n".join(self.rows("{ Suffix Modifier }", "+12% to Fire Resistance", level=5)))

    def test_modifiers_from_essences_and_desecration(self):
        """They can look like normal ones. The game marks them, and an item is only certain without such a second explanation."""
        fire = "+7% to Fire Resistance"
        self.assertEqual(self.rows("{ Suffix Modifier }", fire)[0], '{ Suffix Modifier "of Heat" (Tier: 2) }', "not marked, so it is the normal one")
        self.assertEqual(self.rows("{ Desecrated Suffix Modifier }", fire)[0], "{ Desecrated Suffix Modifier }")
        self.assertEqual(self.rows("{ Desecrated Suffix Modifier }", "+12% to Fire Resistance", level=5)[0], '{ Desecrated Suffix Modifier "of Coal" (Tier: 1) }', "they can be better than the item level")
        self.assertEqual(self.rows("{ Prefix Modifier }", "+22 to Armour")[0], "{ Prefix Modifier }", "from the essence or not")

    def test_a_modifier_of_a_bloodvial_with_two_lines(self):
        """It counts once. As two unknown lines it left no room for the other two suffixes, and neither of them got its tier."""
        page = PAGE["Rings"]
        more = {**page, "normal": [*page["normal"], ["of the Brute", 2, 1, ["Strength"], "+(5-8) to Strength"]],
                "bloodmark": [["The Blackblooded", 2, 65, ["Disks"], "Your Disks are Vampiric / Trigger Blood Pool when they expire"]]}
        with mock.patch.dict(PAGE, Rings=more):
            r = self.rows("{ Suffix Modifier }", "Your Disks are Vampiric", "{ Suffix Modifier }", "Trigger Blood Pool when they expire",
                          "{ Suffix Modifier }", "+12% to Fire Resistance", "{ Suffix Modifier }", "+6 to Strength", level=70)
        self.assertEqual(r[4:], ['{ Suffix Modifier "of Coal" (Tier: 1) }', "+12(11-15)% to Fire Resistance", '{ Suffix Modifier "of the Brute" (Tier: 1) }', "+6(5-8) to Strength"])

    def test_a_known_name(self):
        """The name of a magic item says what its modifier is called, so two overlapping ranges are no problem."""
        self.assertEqual(self.rows('{ Prefix Modifier "Healthy" }', "+22 to maximum Life", level=90)[0], '{ Prefix Modifier "Healthy" (Tier: 2) }')
        self.assertEqual(self.rows('{ Prefix Modifier "Stout" }', "+22 to maximum Life", level=90)[0], '{ Prefix Modifier "Stout" (Tier: 1) }')
        self.assertEqual(self.rows('{ Prefix Modifier "Unknown" }', "+22 to maximum Life")[0], '{ Prefix Modifier "Unknown" }')

    def test_the_rest_is_there_already(self):
        """An item of which only one tier was missing."""
        known = ('{ Prefix Modifier "Healthy" (Tier: 2) }', "+22(20-29) to maximum Life")
        self.assertEqual(self.rows("{ Fractured Suffix Modifier }", "+12% to Fire Resistance", *known), ['{ Fractured Suffix Modifier "of Coal" (Tier: 1) }', "+12(11-15)% to Fire Resistance", *known])
        self.assertEqual(self.rows(*known, "{ Suffix Modifier }", "+500 to something"), [*known, "{ Suffix Modifier }", "+500 to something"])

    def test_not_certain(self):
        life = ("{ Prefix Modifier }", "+22 to maximum Life")
        self.assertNotIn("Tier", "\n".join(self.rows(*life, level=90)), "two modifiers have this value")
        self.assertNotIn("Tier", "\n".join(self.rows("{ Prefix Modifier }", "+500 to maximum Life", "{ Suffix Modifier }", "Something new")))
        for more in ("Corrupted\n--------\n", "Quality (Life Modifiers): +20%\n--------\n"):
            self.assertNotIn("Tier", "\n".join(self.rows(*life, more=more)), "these values can be changed")


if __name__ == "__main__":
    unittest.main()
