-- Makes characters inside of the real Path of Building 2 and returns what they are, for pob_make.py. MAKE(seed, what) → JSON
local host = HOST
local main, json = host.main.main, require("dkjson")
local BuildExport = LoadModule("Modules/BuildExportPoE2")
local R = math.random
local function pick(t) return t[R(#t)] end
local function plain(t) return (tostring(t):gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", "")) end
local function frame() local p = PCall(host.main.OnFrame, host.main); p = p or host.main.promptMsg; host.main.promptMsg = nil; if p then error(plain(p), 0) end end
local problems = {}
local function try(what, f, ...)
	local r = { pcall(f, ...) }
	if not r[1] then problems[#problems + 1] = what .. ": " .. plain(r[2]):sub(1, 300); return nil end
	return unpack(r, 2, table.maxn(r))
end
local A = { "Doom", "Gale", "Storm", "Grim", "Ember", "Hollow", "Onslaught", "Corpse", "Rapture", "Viper", "Miracle", "Dread" }
local B = { "Hold", "League", "Shroud", "Turn", "Grip", "Post", "Nail", "Star", "Knot", "Whorl", "Song", "Bane" }
-- which kinds of bases go into a slot
local KINDS = { Helmet = { "Helmet" }, ["Body Armour"] = { "Body Armour" }, Gloves = { "Gloves" }, Boots = { "Boots" }, Belt = { "Belt" }, Amulet = { "Amulet" }, ["Ring 1"] = { "Ring" }, ["Ring 2"] = { "Ring" } }
local ONE, TWO, OFF = { "Wand", "Sceptre", "One Hand Mace", "One Hand Sword", "One Hand Axe", "Dagger", "Claw", "Flail", "Spear" },
	{ "Staff", "Bow", "Crossbow", "Two Hand Mace", "Two Hand Sword", "Two Hand Axe", "Talisman", "Warstaff" }, { "Shield", "Focus", "Buckler" }
local byType, bases
local function prepare()
	byType, bases = {}, {}
	for id, b in pairs(data.itemBases) do bases[#bases + 1] = { id = id, base = b } end
	table.sort(bases, function(x, y) return x.id < y.id end)
	for _, x in ipairs(bases) do
		if not x.base.hidden then local t = x.base.type; byType[t] = byType[t] or {}; table.insert(byType[t], x) end
	end
end
local function lines(item)
	local out = {}
	for _, part in ipairs({ "enchantModLines", "runeModLines", "implicitModLines", "explicitModLines" }) do
		for _, m in ipairs(item[part] or {}) do
			local n = m.line and m.line ~= "" and item:GetModLineVariantCount(m) or 0
			for _ = 1, n do
				local shown = itemLib.formatModLine(m, nil, true)
				if shown then out[#out + 1] = { part = part:gsub("ModLines", ""), text = plain(shown), raw = m.line, range = m.range, bonded = m.bonded and true or nil, disabled = m.disabled and true or nil } end
			end
		end
	end
	return out
end
local function describe(item)
	local d = { name = item.title or ((item.namePrefix or "") .. item.baseName .. (item.nameSuffix or "")), base = item.baseName, rarity = item.rarity, type = item.type, class = item.base.type, sub = item.base.subType, quality = item.quality, catalyst = item.catalyst, catalystQuality = item.catalystQuality,
		sockets = item.itemSocketCount or 0, lines = lines(item), corrupted = item.corrupted and true or nil, mirrored = item.mirrored and true or nil, level = item.requirements and item.requirements.level, itemLevel = item.itemLevel,
		req = item.requirements and { str = item.requirements.strMod or item.requirements.str, dex = item.requirements.dexMod or item.requirements.dex, int = item.requirements.intMod or item.requirements.int }, raw = item:BuildRaw() }
	if item.armourData then d.armour = { Armour = item.armourData.Armour, Evasion = item.armourData.Evasion, EnergyShield = item.armourData.EnergyShield, Ward = item.armourData.Ward, BlockChance = item.armourData.BlockChance } end
	local w = item.weaponData and item.weaponData[1]
	if w and item.base.weapon then
		d.weapon = { rate = w.AttackRate, crit = w.CritChance }
		for _, k in ipairs({ "Physical", "Fire", "Cold", "Lightning", "Chaos" }) do d.weapon[k] = w[k .. "Max"] and w[k .. "Max"] > 0 and { w[k .. "Min"], w[k .. "Max"] } or nil end
	end
	if item.flaskData then local f = item.flaskData; d.flask = { life = f.lifeTotal, mana = f.manaTotal, duration = f.duration, charges = f.chargesMax, use = f.chargesUsed, instant = f.instantPerc } end
	if item.charmData then local f = item.charmData; d.charm = { duration = f.duration, charges = f.chargesMax, use = f.chargesUsed } end
	d.spirit = item.spiritValue
	return d
end
local function runesFor(item)
	if not item.itemSocketCount or item.itemSocketCount == 0 then return end
	local base, special = item:GetSocketedAugmentTypes()
	local fit = {}
	for name, r in pairs(data.itemMods.Runes) do if r[base] or r[special] then fit[#fit + 1] = name end end
	table.sort(fit)
	for i = 1, item.itemSocketCount do item.runes[i] = #fit > 0 and R(4) > 1 and pick(fit) or "None" end
	item:UpdateRunes()
end
local function craft(x, rarity)
	local base, item = x.base, new("Item"):Item()
	item.name, item.base, item.baseName, item.charmLimit, item.spiritValue = base.name, base, base.name, base.charmLimit, base.spirit
	for _, k in ipairs({ "buffModLines", "enchantModLines", "runeModLines", "classRequirementModLines", "implicitModLines", "explicitModLines", "sockets", "runes" }) do item[k] = {} end
	item.quality = base.quality and 0 or nil
	if base.socketLimit and (base.weapon or base.armour or base.tags.wand or base.tags.staff or base.tags.sceptre) then
		for _ = 1, base.socketLimit do table.insert(item.sockets, { group = 0 }) end
		item.itemSocketCount = #item.sockets
	end
	item.crafted, item.rarity = rarity ~= "NORMAL" or nil, rarity
	if rarity == "RARE" then item.title = pick(A) .. " " .. pick(B) end
	if base.implicit then
		local i = 1
		for line in base.implicit:gmatch("[^\n]+") do
			local modList, extra = modLib.parseMod(line)
			table.insert(item.implicitModLines, { line = line, extra = extra, modList = modList or {}, modTags = base.implicitModTypes and base.implicitModTypes[i] or {} }); i = i + 1
		end
	end
	if base.variantList then item.variantList, item.variant, item.baseLines = copyTable(base.variantList, true), R(#base.variantList), {} end
	item:NormaliseQuality(); item:BuildAndParseRaw()
	for _, m in ipairs(item.implicitModLines) do if m.line:match("%(%-?[%d%.]+%-%-?[%d%.]+%)") then m.range = R(0, 1000) / 1000 end end
	if item.quality then item.quality = pick({ 0, 0, 5, 12, 20, 20, 23 }) end
	item.itemLevel = R(2, 86)
	if rarity ~= "NORMAL" and item.affixes then
		local groups, most = {}, rarity == "MAGIC" and 1 or 3
		local ids = {}
		for id in pairs(item.affixes) do ids[#ids + 1] = id end
		table.sort(ids)
		for _, kind in ipairs({ "Prefix", "Suffix" }) do
			local list, want = item[kind:lower() .. "es"], R(rarity == "MAGIC" and 0 or 1, most)
			if type(list) == "table" then
				local n = 0
				for _ = 1, 300 do
					if n >= want then break end
					local id = pick(ids); local mod = item.affixes[id]
					if mod.type == kind and not groups[mod.group] and (item:GetModSpawnWeight(mod) or 0) > 0 then
						groups[mod.group] = true; n = n + 1
						list[n] = { modId = id, range = R(0, 1000) / 1000 }
						if rarity == "RARE" and R(12) == 1 then list[n][pick({ "fractured", "desecrated", "crafted" })] = true end
					end
				end
			end
		end
		item:Craft()
	end
	if (item.base.type == "Ring" or item.base.type == "Amulet") and R(3) == 1 then item.catalyst, item.catalystQuality = R(13), pick({ 10, 20 }) end
	try("runes", runesFor, item)
	if R(5) == 1 then item.corrupted = true end
	item:BuildAndParseRaw(); item:BuildModList()
	return item
end
local function unique(wanted)
	local fit = {}
	for name, u in pairs(main.uniqueDB.list) do if u.base and wanted[u.base.type] then fit[#fit + 1] = name end end
	table.sort(fit)
	if #fit == 0 then return end
	local u = main.uniqueDB.list[pick(fit)]
	local item = new("Item"):Item(u:BuildRaw())
	if item.variantList and not item:UsesVersionedOrGroupedVariants() then
		item.variant = R(#item.variantList)
		for _, k in ipairs({ "", "2", "3", "4", "5" }) do if item["hasAltVariant" .. k] then item["variantAlt" .. k] = R(#item.variantList) end end
	end
	for _, part in ipairs({ "implicitModLines", "explicitModLines" }) do for _, m in ipairs(item[part]) do if m.range or m.line:match("%(%-?[%d%.]+%-%-?[%d%.]+%)") then m.range = R(0, 1000) / 1000 end end end
	if item.quality then item.quality = pick({ 0, 20 }) end
	item:BuildAndParseRaw()
	try("runes of a unique", runesFor, item)
	if R(5) == 1 then item.corrupted = true end
	item:BuildAndParseRaw(); item:BuildModList()
	return item
end
local function some(kinds, forced)
	local kind = forced or pick(kinds)
	local list = byType[kind]
	if not list then return end
	local r = R(10)
	if r <= 2 then local u = try("unique " .. kind, unique, { [kind] = true }); if u then return u end end
	return try("craft " .. kind, craft, pick(list), (r == 3 or r == 4 or kind:find("Flask") or kind == "Charm") and pick({ "NORMAL", "MAGIC", "MAGIC", "MAGIC" }) or "RARE")
end
local function equip(items, slot, item)
	if not item or not items.slots[slot] or not items:IsItemValidForSlot(item, slot, items.activeItemSet) then return false end
	items:AddItem(item, true); items.slots[slot]:SetSelItemId(item.id); items:PopulateSlots()
	return true
end
local function gear(build, forced)
	local items = build.itemsTab
	for _, slot in ipairs({ "Helmet", "Body Armour", "Gloves", "Boots", "Belt", "Amulet", "Ring 1", "Ring 2" }) do if R(12) > 1 then equip(items, slot, some(KINDS[slot])) end end
	for n, pair in ipairs({ { "Weapon 1", "Weapon 2" }, { "Weapon 1 Swap", "Weapon 2 Swap" }, { "Weapon 1 Set 3", "Weapon 2 Set 3" } }) do
		if n == 1 or R(3) > 1 then
			local two = R(2) == 1
			local kind = forced and forced[n] or pick(two and TWO or ONE)
			local ok = equip(items, pair[1], some(nil, kind))
			if ok and kind == "Bow" then equip(items, pair[2], some(nil, "Quiver")) elseif ok and not two then equip(items, pair[2], some(R(2) == 1 and OFF or ONE)) end
			if n > 1 and R(4) == 1 and items.slots[pair[1]] then items.slots[pair[1]]:SetSelItemId(items.slots["Weapon 1"].selItemId) end
		end
	end
	equip(items, "Flask 1", some(nil, "Flask")); equip(items, "Flask 2", some(nil, "Flask"))
	for i = 1, 6 do if R(2) == 1 then equip(items, "Charm " .. i, some(nil, "Charm")) end end
end
local function passives(build, wanted)
	local spec = build.spec
	local ids = {}
	for id, n in pairs(spec.nodes) do if n.path and #n.path > 0 and #n.path < 14 and not n.isMultipleChoiceOption and n.type ~= "ClassStart" and n.type ~= "AscendClassStart" then ids[#ids + 1] = id end end
	table.sort(ids)
	for _ = 1, wanted do
		local n = spec.nodes[pick(ids)]
		if n and not n.alloc and n.path and #n.path < 14 then
			spec.allocMode, spec.attributeIndex = R(4) == 1 and R(2) or 0, R(3)
			try("passive", spec.AllocNode, spec, n)
		end
	end
	spec.allocMode = 0
end
local function gems(build)
	local tab, active, support = build.skillsTab, {}, {}
	for id, g in pairs(data.gems) do
		if g.grantedEffect and not g.grantedEffect.hideFromSideBar and g.gameId then table.insert(g.grantedEffect.support and support or active, id) end
	end
	table.sort(active); table.sort(support)
	for _ = 1, R(2, 7) do
		local group = { label = "", enabled = R(10) > 1, mainActiveSkill = 1, gemList = {} }
		local function add(id, level) table.insert(group.gemList, { gemId = id, level = level, quality = pick({ 0, 0, 7, 20 }), corrupted = false, corruptLevel = 0, enabled = R(12) > 1, enableGlobal1 = true, enableGlobal2 = true, count = 1 }) end
		add(pick(active), R(1, 20))
		for _ = 1, R(0, 5) do add(pick(support), 1) end
		tab:ProcessSocketGroup(group); table.insert(tab.socketGroupList, group)
	end
end
local function skillsOf(set)
	local out = {}
	for _, g in ipairs(set.socketGroupList) do
		local x = { enabled = g.enabled and true or false, source = g.source, slot = g.slot, gems = {} }
		for _, m in ipairs(g.gemList) do table.insert(x.gems, { name = m.nameSpec, id = m.gemData and m.gemData.gameId, level = m.level, corrupt = m.corruptLevel, quality = m.quality, enabled = m.enabled and true or false, support = m.gemData and m.gemData.grantedEffect.support and true or false }) end
		out[#out + 1] = x
	end
	return out
end
local STATS = { "Str", "Dex", "Int", "Life", "EnergyShield", "Mana", "Spirit", "FireResist", "ColdResist", "LightningResist", "ChaosResist", "FireResistOverCap", "ColdResistOverCap", "LightningResistOverCap", "ChaosResistOverCap", "Armour", "Evasion", "EffectiveBlockChance", "ReqStr", "ReqDex", "ReqInt" }
function MAKE(seed, forced)
	seed = tonumber(seed); math.randomseed(seed); for _ = 1, 5 do R() end
	problems = {}
	if not byType then prepare() end
	local order = {}
	for k in (forced or ""):gmatch("[^,]+") do order[#order + 1] = k end
	main:SetMode("BUILD", false, "Check " .. seed); frame()
	local build = main.modes["BUILD"]
	local spec = build.spec
	local classes = {}
	for id, c in pairs(spec.tree.classes) do if type(id) == "number" and c.classes and c.classes[1] then classes[#classes + 1] = id end end
	table.sort(classes)
	spec:SelectClass(pick(classes)); spec:SelectAscendClass(R(0, #spec.curClass.classes))
	build.characterLevelAutoMode = false; build.characterLevel = R(100); if build.controls.characterLevel then build.controls.characterLevel:SetText(build.characterLevel) end
	try("passives", passives, build, R(3, 26)); try("gear", gear, build, #order > 0 and order or nil); try("gems", gems, build)
	if R(3) == 1 then build.configTab.input.resistancePenalty = pick({ 0, -10, -20, -30, -60 }) end
	build.modFlag, build.buildFlag = true, true
	frame(); frame()
	local out = { seed = seed, level = build.characterLevel, class = spec.curClassName, ascendancy = spec.curAscendClassName, tree = spec.treeVersion, items = {}, nodes = {}, attributes = {}, stats = {}, slots = {} }
	for name, s in pairs(build.itemsTab.slots) do
		if not s.nodeId then
			out.slots[#out.slots + 1] = name
			local item = build.itemsTab.items[s.selItemId]
			if item then out.items[name] = try("describe " .. name, describe, item) end
		end
	end
	for id, n in pairs(spec.allocNodes) do
		if id < 65536 then out.nodes[tostring(id)] = { mode = n.allocMode or 0, type = n.type, asc = n.ascendancyName, id = n.stringId, name = n.dn, linked = n.linked and #n.linked or 0 } end
		local o = spec.hashOverrides[id]; if o and o.isAttribute then out.attributes[tostring(id)] = o.dn end
	end
	out.skills = skillsOf(build.skillsTab.skillSets[build.skillsTab.activeSkillSetId])
	local o = build.calcsTab.mainOutput or {}
	for _, k in ipairs(STATS) do if type(o[k]) == "number" and o[k] == o[k] and math.abs(o[k]) < 1e15 then out.stats[k] = o[k] end end
	out.code = common.base64.encode(Deflate(build:SaveDB("code"))):gsub("+", "-"):gsub("/", "_")
	out.file = try("build file", function() return (assert(BuildExport.Export(build, { name = "Check " .. seed, author = "Check" }, { specIndex = build.treeTab.activeSpec, skillSetId = build.skillsTab.activeSkillSetId, itemSetId = build.itemsTab.activeItemSetId }))) end)
	out.problems = problems
	return json.encode(out)
end
function TYPES() if not byType then prepare() end; local t = {}; for k, v in pairs(byType) do t[k] = #v end; local u = 0; for _ in pairs(main.uniqueDB.list) do u = u + 1 end; return json.encode({ types = t, uniques = u }) end
