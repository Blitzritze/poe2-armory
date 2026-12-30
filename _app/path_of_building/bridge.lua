-- The questions the Armory asks Path of Building 2. Every function gets texts and returns a table, CALL() turns it into JSON.
-- Everything that is used of the sources is in this file, so after an update there is one place to look.

local HOST = HOST
local commands, build, main = {}, nil, nil
local PAUSE = 200 -- of the garbage collector: the normal value. Launch.lua sets 400, which is a bit faster but takes up to 1.6 GB instead of 0.8, next to the game

-- JSON. Numbers without a value (a division by zero, “cannot die”) become texts, JSON has no word for them
local escapes = { ['"'] = '\\"', ["\\"] = "\\\\", ["\n"] = "\\n", ["\r"] = "\\r", ["\t"] = "\\t" }
local function json(v)
	if type(v) == "number" then
		return v ~= v and '"nan"' or v == math.huge and '"inf"' or v == -math.huge and '"-inf"' or string.format("%.14g", v)
	elseif type(v) == "string" then
		return '"' .. v:gsub('[%c"\\]', function(c) return escapes[c] or string.format("\\u%04x", c:byte()) end) .. '"'
	elseif type(v) == "table" then
		local out = {}
		if v[1] ~= nil or next(v) == nil then
			for i, x in ipairs(v) do out[i] = json(x) end
			return "[" .. table.concat(out, ",") .. "]"
		end
		for k, x in pairs(v) do out[#out + 1] = json(tostring(k)) .. ":" .. json(x) end
		table.sort(out)
		return "{" .. table.concat(out, ",") .. "}"
	end
	return v == nil and "null" or tostring(v)
end

local function plain(text) return (tostring(text):gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", "")) end

-- An error inside of the sources does not come up as an error: they show it in their window. This asks for it.
local function frame()
	local problem = PCall(HOST.main.OnFrame, HOST.main)
	problem = problem or HOST.main.promptMsg
	HOST.main.promptMsg = nil
	if problem then
		error(plain(problem), 0)
	end
end

-- The sources complete the name of a gem like an abbreviation. So one they do not have became another one, with its numbers: “Flow” was “Rakiata's Flow”, and
-- “Reap” of a staff “Reaper's Invocation”. Only the whole name counts. Answers whether the place to change this is still there
local function onlyWholeNames()
	if not common.classes["SkillsTab"] then LoadModule("Classes/SkillsTab") end
	local tab = common.classes["SkillsTab"]
	local find = tab and tab.FindSkillGem
	if find then
		function tab:FindSkillGem(name)
			local problem, gem = find(self, name)
			if gem and gem.name:lower() ~= name:lower() then
				return "Unrecognised gem name '" .. name .. "'"
			end
			return problem, gem
		end
	end
	return find
end

function commands.start()
	dofile("Launch.lua")
	collectgarbage("setpause", PAUSE)
	if not HOST.main then
		error("Launch.lua does not register the program any more", 0)
	end
	HOST.main:OnInit()
	frame()
	main = HOST.main.main
	-- The lists of all uniques and rares are read a bit in every frame. The requirements of uniques come from there.
	-- Only this step is called: a whole frame would also draw the passive tree, which costs a second in total
	local steps = 0
	while main.onFrameFuncs and main.onFrameFuncs["LoadItems"] and steps < 5000 do
		local problem = PCall(main.onFrameFuncs["LoadItems"])
		if problem then
			error(plain(problem), 0)
		end
		steps = steps + 1
	end
	build = main.modes["BUILD"]
	-- Sceptres are missing in this list. So the program takes them for two-handed as soon as another one is tried out, and calculates without the offhand
	if data and data.weaponTypeInfo and not data.weaponTypeInfo["Sceptre"] then
		data.weaponTypeInfo["Sceptre"] = { oneHand = true, melee = false, flag = "Sceptre" }
	end
	local parts = { -- what this file uses: if one of them is gone, the app has to say that this version is too new for it
		["build.Init"] = build and build.Init, ["main.SetMode"] = main.SetMode, ["new"] = new, ["data.itemBases"] = data and data.itemBases,
		["SkillsTab.FindSkillGem"] = onlyWholeNames(),
	}
	local gone = {}
	for _, name in ipairs({ "build.Init", "main.SetMode", "new", "data.itemBases", "SkillsTab.FindSkillGem" }) do
		if not parts[name] then gone[#gone + 1] = name end
	end
	return { version = HOST.main.versionNumber, tree = latestTreeVersion, gone = gone }
end

-- Results ------------------------------------------------------------------------------------------------------------------
-- Names as in the output of the sources
local STATS = { "Life", "Mana", "EnergyShield", "Ward", "Spirit", "SpiritUnreserved", "Str", "Dex", "Int", "FireResistTotal", "ColdResistTotal", "LightningResistTotal",
	"ChaosResistTotal", "PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken", "LightningMaximumHitTaken", "ChaosMaximumHitTaken",
	"LifeRegenRecovery", "ManaRegenRecovery", "EffectiveMovementSpeedMod", "EvadeChance", "DeflectChance", "EffectiveBlockChance", "StunThreshold" }
local DAMAGE = { "AverageDamage", "Speed", "TotalDot", "ManaCostRaw", "LifeCost", "AreaOfEffectMod", "Duration", "Cooldown", "ProjectileCount" }
local function numbers(output, names)
	local out = {}
	for _, name in ipairs(names) do
		if type(output[name]) == "number" then
			out[name] = output[name]
		end
	end
	return out
end

-- A build that is not accepted ends in a small window with a message. Its text is the reason.
local function popup()
	local out = {}
	for _, window in ipairs(main.popups or {}) do
		for _, control in pairs(window.controls or {}) do
			local label = control.label
			if type(label) == "function" then label = label() end
			if type(label) == "string" and #label > 8 then out[#out + 1] = plain(label) end
		end
	end
	main.popups = {}
	table.sort(out)
	return out[1] and table.concat(out, " ")
end

local ready -- set by commands.load
-- The skill window of the game leaves out damage of a random element, the sources count a third of it for each one
local function withoutRandomElement(env)
	local skill = env.player.mainSkill
	for _, name in ipairs({ "DamageGainAsRandom", "PhysicalDamageGainAsRandom" }) do
		local sum = skill and skill.skillModList:Sum("BASE", skill.skillCfg, name) or 0
		if sum > 0 then
			env.player.modDB:NewMod(name, "BASE", -sum, "Armory")
		end
	end
end

-- Calculates with something else than what the build has, for example another item. set: the weapon set that is active meanwhile, every skill
-- belongs to it. defence: with the largest hits, they take a while and the damage of a skill does not need them. gem, part: for this part of a skill (“Fissures” or “Vines”). shown: the numbers of the skill window of the game instead, without an
-- enemy. Nothing of the build stays changed
local function calculate(set, what, defence, gem, part, shown)
	if not ready then
		error("no character is loaded", 0)
	end
	local calcs, active, input = build.calcsTab.calcs, build.itemsTab.activeItemSet, build.calcsTab.input
	local setBefore, modeBefore, partBefore, partShown = active.weaponSet, input.misc_buffMode, gem and gem.statSet, gem and gem.statSetCalcs
	active.weaponSet, input.misc_buffMode = set, "BUFFED"
	local effect = gem and gem.gemData and gem.gemData.grantedEffect
	if effect then
		gem.statSet, gem.statSetCalcs = { [effect.id] = part }, { [effect.id] = part }
	end
	local ok, env = pcall(function()
		local env = calcs.initEnv(build, shown and "CALCS" or "CALCULATOR", what)
		env.triggerSourceCache = {}
		if shown then
			withoutRandomElement(env)
		end
		calcs.perform(env, not defence)
		return env
	end)
	active.weaponSet, input.misc_buffMode = setBefore, modeBefore
	if effect then
		gem.statSet, gem.statSetCalcs = partBefore, partShown
	end
	if not ok then
		error(plain(env), 0)
	end
	return env
end

-- Life and defences. The weapon set is always named, because otherwise the sources take the other one for a skill that only works with those weapons
local function stats(set, what)
	local with = { weaponSet = set }
	for k, v in pairs(what or {}) do with[k] = v end
	return numbers(calculate(set, with, true).player.output, STATS)
end

-- The skills in the order of the app: {place in the list of the sources, group}. What a passive or an item grants is no gem for them, so ours stays unknown,
-- and they add a group of their own for it. That one has the numbers, and gets the supports of ours. The skill of an item only counts with the level the item
-- says: for a few the sources do not know the higher ones
local own = {}
local function findOwn()
	local list = build.skillsTab.socketGroupList
	own = {}
	for i, group in ipairs(list) do
		local gem = group.gemList[1]
		if not group.source and gem then
			own[#own + 1] = { i, group }
			for k, other in ipairs(not gem.gemData and not gem.grantedEffect and list or {}) do
				local granted = other.gemList[1]
				if granted and (other.sourceNode or other.sourceItem and granted.level == granted.sourceLevel) and (granted.nameSpec == gem.nameSpec or granted.gemData and granted.gemData.name == gem.nameSpec) then
					for n = 2, #group.gemList do other.gemList[n] = group.gemList[n] end
					build.skillsTab:ProcessSocketGroup(other)
					own[#own], group.armoryKnown = { k, other }, true
					build.buildFlag = true
					break
				end
			end
		end
	end
end

-- The damage of a skill: as in the skill window of the game, and against the enemy. what: the change to calculate with
local function damage(set, i, group, what)
	local gem, with = group.gemList[1], { mainSocketGroup = i, weaponSet = set }
	if not gem.gemData and not gem.grantedEffect then
		return { name = gem.nameSpec or "", minion = false, off = true } -- without a skill the sources calculate the default attack
	end
	for k, v in pairs(what or {}) do with[k] = v end
	local env = calculate(set, with)
	local skill = env.player.mainSkill
	local flags = skill and skill.activeEffect and skill.activeEffect.statSet and skill.activeEffect.statSet.skillFlags or {}
	local shown = calculate(set, with, false, gem, 1, true).player.output
	local d = numbers(shown.Minion or shown, DAMAGE)
	d.EnemyDamage = numbers(env.player.output.Minion or env.player.output, DAMAGE).AverageDamage
	d.name, d.minion, d.off = gem.nameSpec or "", shown.Minion ~= nil, flags.disable and true or false
	return d
end

-- The damage of every skill the app has handed over, with this weapon set. only: “1,3” for some of them, the others are false, “all” or nothing for all
local function skills(set, what, only)
	local out = {}
	for n, x in ipairs(own) do
		out[n] = (not only or only == "all" or ("," .. only .. ","):find("," .. n .. ",", 1, true) ~= nil) and damage(set, x[1], x[2], what)
	end
	return out
end

-- Every part of every skill, as the tabs in the skill window of the game
local function parts(set)
	local out = {}
	for _, x in ipairs(own) do
		local i, gem = x[1], x[2].gemList[1]
		local effect = gem.gemData and gem.gemData.grantedEffect
		if effect then
			for n, part in ipairs(effect.statSets or {}) do
				local with = { mainSocketGroup = i, weaponSet = set }
				local output, enemy = calculate(set, with, false, gem, n, true).player.output, calculate(set, with, false, gem, n).player.output
				local d = numbers(output.Minion or output, DAMAGE)
				d.EnemyDamage = numbers(enemy.Minion or enemy, DAMAGE).AverageDamage
				d.name, d.part, d.minion = gem.nameSpec or "", #effect.statSets > 1 and tostring(part.label or n) or "", output.Minion ~= nil
				out[#out + 1] = d
			end
		end
	end
	return out
end

-- Lines of an item that are not calculated: {line, what is not understood}
local function unread(item)
	local out = {}
	for _, list in ipairs({ "enchantModLines", "runeModLines", "implicitModLines", "explicitModLines" }) do
		for _, line in ipairs(item[list] or {}) do
			if line.extra and not line.bonded then
				out[#out + 1] = { line.line, tostring(line.extra) }
			end
		end
	end
	return out
end

local function describe(item)
	local lines = {}
	for _, list in ipairs({ "enchantModLines", "runeModLines", "implicitModLines", "explicitModLines" }) do
		lines[list] = {}
		for i, line in ipairs(item[list] or {}) do
			-- as the game shows it: without what a catalyst adds, but runes with what increases their effect
			lines[list][i] = itemLib.applyRange(line.line, line.range or 1, list == "runeModLines" and line.displayValueScalar or nil)
		end
	end
	local armour = item.armourData or {}
	local weapon = item.weaponData and item.weaponData[1] or {}
	return { name = item.name, base = item.baseName or "", rarity = item.rarity, quality = item.quality, level = item.requirements and item.requirements.level,
		runes = item.runes, lines = lines, unread = unread(item), armour = armour.Armour, evasion = armour.Evasion, energy_shield = armour.EnergyShield,
		physical_min = weapon.PhysicalMin, physical_max = weapon.PhysicalMax, attacks = weapon.AttackRate, crit = weapon.CritChance,
		grants = item.grantedSkills and item.grantedSkills[1] ~= nil }
end

local function slots()
	local out = {}
	for name, slot in pairs(build.itemsTab.slots) do
		local item = build.itemsTab.items[slot.selItemId]
		if item then out[name] = describe(item) end
	end
	return out
end

local function groups()
	local out = {}
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		local gems = {}
		for k, gem in ipairs(group.gemList) do
			gems[k] = { name = gem.nameSpec, known = gem.gemData ~= nil or gem.grantedEffect ~= nil or k == 1 and group.armoryKnown or false, level = gem.level, problem = gem.errMsg and plain(gem.errMsg) }
		end
		out[i] = { gems = gems, source = group.source, label = group.displayLabel and plain(group.displayLabel), main = i == build.mainSocketGroup }
	end
	return out
end

-- Lines of passives that are not calculated: {passive = {lines}}
local function ignoredLines()
	local out = {}
	for id, node in pairs(build.spec.nodes) do
		for i, line in ipairs(node.sd or {}) do
			local found = node.mods and node.mods[i]
			if not found or found.extra or not found.list then
				out[tostring(id)] = out[tostring(id)] or {}
				table.insert(out[tostring(id)], line)
			end
		end
	end
	return out
end

-- “for Plant Skills” means the same as “with Plant Skills”, but only one of them is understood. Changes the passives in the memory of this process
local function reword()
	for id, node in pairs(build.spec.nodes) do
		for i, line in ipairs(node.sd or {}) do
			local found, other = node.mods and node.mods[i], line:gsub(" for (%a+) Skills$", " with %1 Skills")
			if found and found.extra and other ~= line and node.modList then
				local list, extra = modLib.parseMod(other)
				if list and #list > 0 and not extra then
					for _, mod in ipairs(list) do
						mod.source = "Tree:" .. id
						node.modList:AddMod(mod)
					end
					node.mods[i] = { list = list }
				end
			end
		end
	end
end

-- Questions ----------------------------------------------------------------------------------------------------------------
ready = false -- a refused build leaves the sources in a state in which they give wrong numbers without a message

function commands.load(xml)
	ready = false
	if GlobalCache and GlobalCache.cachedData and wipeGlobalCache then
		wipeGlobalCache()
	end
	main:SetMode("BUILD", false, "Armory", xml)
	frame()
	local problem = popup()
	if problem or not build.calcsTab or not build.calcsTab.mainOutput then
		error("the build was not accepted: " .. (problem or "no reason given"), 0)
	end
	reword()
	build.buildFlag = true
	frame()
	findOwn()
	if build.buildFlag then frame() end
	ready = true
	local passives = {}
	for id in pairs(build.spec.allocNodes) do passives[#passives + 1] = tostring(id) end
	return { stats = stats(1), items = slots(), groups = groups(), class = build.spec.curClassName,
		ascendancy = build.spec.curAscendClassName, level = build.characterLevel, passives = passives,
		sets = build.itemsTab.GetWeaponSetCount and build.itemsTab:GetWeaponSetCount() or 2 }
end

function commands.ignored() return { lines = ignoredLines() } end
function commands.skills(set) return { skills = skills(tonumber(set)) } end
function commands.parts(set) return { parts = parts(tonumber(set)) } end

-- What the numbers are with another item. slot: as in the sources, for example “Ring 1”. grants, here and for passives: something in it brings a skill,
-- for example a herald. The sources only add such a skill, or take it away, when they load a character. only: for these skills. bare: without Life and defences
function commands.item(set, slot, text, only, bare)
	if not build.itemsTab.slots[slot] then
		error("unknown slot " .. tostring(slot), 0)
	end
	local item = new("Item"):Item(text)
	if not item.base then
		error("this item is not known to Path of Building 2", 0)
	end
	return { stats = not bare and stats(tonumber(set), { repSlotName = slot, repItem = item }) or nil,
		skills = skills(tonumber(set), { repSlotName = slot, repItem = item }, only), item = describe(item) }
end

-- What other passives change. ids: “1,2,3” for more, “-1” for one that is taken away, “1:2” for one that only counts in weapon set 2, all of them together
function commands.nodes(set, ids)
	local add, remove, counts = {}, {}, {}
	for sign, id, only in ids:gmatch("(%-?)(%d+):?(%d*)") do
		local node = build.spec.nodes[tonumber(id)]
		if not node then
			error("unknown passive " .. id, 0)
		end
		(sign == "-" and remove or add)[node] = true
		if sign ~= "-" then counts[node] = tonumber(only) or 0 end
	end
	local what, grants = { addNodes = add, removeNodes = remove }, false
	for node, only in pairs(counts) do counts[node], node.allocMode = node.allocMode or 0, only end
	local ok, out = pcall(function() return { stats = stats(tonumber(set), what), skills = skills(tonumber(set), what) } end)
	for node, before in pairs(counts) do node.allocMode = before end
	if not ok then
		error(plain(out), 0)
	end
	for _, list in ipairs({ add, remove }) do
		for node in pairs(list) do grants = grants or node.grantedSkills ~= nil and node.grantedSkills[1] ~= nil end
	end
	out.grants = grants
	return out
end

-- Do two supports belong to the same category? A skill can only have one of each, and their names do not tell: Accelerated Growth, Malignant Growth
local function same_category(a, b)
	for _, x in ipairs(a.gemData and a.gemData.grantedEffect.gemFamily or {}) do
		for _, y in ipairs(b.gemData and b.gemData.grantedEffect.gemFamily or {}) do
			if x == y then return true end
		end
	end
	return false
end

-- What supports do for a skill: index: its place in the order of the app. Answers {base, without = {one for every own support}, with = {one for every
-- candidate}}. A candidate takes the place of the own supports of its category (instead = their numbers). The group is the same afterwards
function commands.supports(set, index, ...)
	local tab, x = build.skillsTab, own[tonumber(index)]
	if not x then
		error("unknown skill", 0)
	end
	local i, group = x[1], x[2]
	local own, out = group.gemList, { without = {}, with = {} }
	local function try(list)
		group.gemList = list
		tab:ProcessSocketGroup(group)
		return damage(tonumber(set), i, group)
	end
	local function support(name)
		return { nameSpec = sanitiseText and sanitiseText(name) or name, level = 1, quality = 0, enabled = true, enableGlobal1 = true, enableGlobal2 = true,
			count = 1, corruptLevel = 0, corrupted = false, -- without accents, as when they load a build
			statSet = {}, statSetCalcs = {}, skillMinionSkillStatSetIndexLookup = {}, skillMinionSkillStatSetIndexLookupCalcs = {} }
	end
	local names = { ... }
	local ok, problem = pcall(function()
		out.base = try(own)
		for k = 2, #own do
			local list = {}
			for n, gem in ipairs(own) do if n ~= k then list[#list + 1] = gem end end
			out.without[k - 1] = try(list)
		end
		for n, name in ipairs(names) do
			local list, instead, gem = {}, {}, support(name)
			group.gemList = { gem }
			tab:ProcessSocketGroup(group) -- finds the gem
			for k, x in ipairs(own) do
				if k > 1 and same_category(gem, x) then instead[#instead + 1] = k - 1 else list[#list + 1] = x end
			end
			table.insert(list, (instead[1] or #own) + 1, gem)
			local d = try(list)
			d.known, d.instead = gem.gemData ~= nil, instead
			out.with[n] = d
		end
	end)
	group.gemList = own
	tab:ProcessSocketGroup(group)
	if not ok then
		error(plain(problem), 0)
	end
	return out
end

function commands.safety() return { refused = HOST.refused, missing = HOST.missing, pause = collectgarbage("setpause", PAUSE) } end
function commands.hang() while true do end end -- for the test of the time limit

function CALL(name, ...)
	if not commands[name] then
		error("unknown command " .. tostring(name), 0)
	end
	return json(commands[name](...))
end
