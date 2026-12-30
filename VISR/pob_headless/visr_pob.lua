-- VISR's bridge into Path of Building 2's own calculations (runs inside PoB's headless mode).
-- visr_load(xml) loads the player's build; visr_compare(itemText) reports what equipping the item
-- (or toggling a flask/charm) changes, using PoB's display stats exactly like its item tooltips.

-- PoB's weapon list has no sceptres (0.28.1), so trying one in the main hand counted as a two-handed weapon and took the
-- shield or focus off. They have no weapon damage, so nothing else in the calculations looks them up there.
data.weaponTypeInfo.Sceptre = data.weaponTypeInfo.Sceptre or { oneHand = true, melee = false, flag = "Sceptre" }

local function actor_changes(out, list, actor, base, new, whose)
	local flags = actor.mainSkill and actor.mainSkill.activeEffect and actor.mainSkill.activeEffect.statSet
		and actor.mainSkill.activeEffect.statSet.skillFlags or {}
	for _, sd in ipairs(list) do
		if sd.stat and (not sd.flag or flags[sd.flag]) and not sd.childStat and sd.stat ~= "SkillDPS"
			and not sd.stat:find("UnreservedPercent$") then -- the amount is listed too, under the same name
			local v1, v2 = new[sd.stat] or 0, base[sd.stat] or 0
			local diff = v1 - v2
			if sd.stat == "FullDPS" and not new[sd.stat] then diff = 0 end
			if type(v1) == "number" and type(v2) == "number" and (diff > 0.001 or diff < -0.001)
				and (not sd.condFunc or sd.condFunc(v1, new) or sd.condFunc(v2, base)) then
				local mult = (sd.pc or sd.mod) and 100 or 1
				local pct = nil
				if sd.compPercent and v1 ~= 0 and v2 ~= 0 then pct = v1 / v2 * 100 - 100 end
				table.insert(out, { label = (whose and "One minion's " or "") .. (sd.label or sd.stat):gsub("%^%x", ""), stat = (whose or "") .. sd.stat,
					before = v2 * mult, after = v1 * mult, diff = diff * mult, pct = pct,
					better = (sd.lowerIsBetter and diff < 0) or (not sd.lowerIsBetter and diff > 0) })
			end
		end
	end
end

local function stat_changes(base, new)
	local out, env = {}, build.calcsTab.mainEnv
	if env.player.mainSkill and env.player.mainSkill.minion and base.Minion and new.Minion then
		actor_changes(out, build.minionDisplayStats, env.minion, base.Minion, new.Minion, "Minion")
	end
	actor_changes(out, build.displayStats, env.player, base, new)
	return out
end

-- How much damage the build does and how hard it is to kill, in a few numbers.
local HIT_TYPES = { "Physical", "Fire", "Cold", "Lightning", "Chaos" }

-- PoB rates some skills by one use instead (Viper Strike, traps, Flameblast): their CombinedDPS is one average hit
-- without its poison and ignite, and 0 for a damage over time skill. Then this is what the same skill does a second, as
-- for every other skill. A triggered one that PoB knows no rate for keeps its average hit.
local function per_second(o)
	local function num(k) return type(o[k]) == "number" and o[k] or 0 end
	local combined, use, hit = num("CombinedDPS"), num("AverageDamage") + num("ImpaleDPS"), num("TotalDPS")
	local more = math.max(1, num("CullMultiplier")) * (o.ReservationDpsMultiplier or 1)
	if math.abs(combined / more - use) > 1e-6 * use or use > 0 and hit == 0 then return combined end
	return (hit + num("ImpaleDPS") * (o.HitSpeed or num("Speed")) + num("TotalDotDPS")) * more
end

local function damage_of(o) return per_second(o) + (o.Minion and per_second(o.Minion) or 0) end

local function dot_of(o)
	local minion = o.Minion and o.Minion.TotalDotDPS
	return (type(o.TotalDotDPS) == "number" and o.TotalDotDPS or 0) + (type(minion) == "number" and minion or 0)
end

local function vitals(o)
	local hits = {}
	for _, t in ipairs(HIT_TYPES) do
		local v = o[t .. "MaximumHitTaken"]
		-- PoB says infinity for a type that can't hurt you; JSON can't
		hits[t] = type(v) == "number" and math.min(v, 1e9) or nil
	end
	return { dps = damage_of(o), ehp = type(o.TotalEHP) == "number" and math.min(o.TotalEHP, 1e9) or 0, hits = hits,
		speed = o.EffectiveMovementSpeedMod }
end

-- An item counts with the quality it has: PoB's own item boxes fill in 20%, which VISR must not do silently
-- (item:NormaliseQuality). This is the same weapon or armour once its quality is raised to 20%, or nil when
-- it has that already or can't be changed any more.
local FULL_QUALITY = 20
local function with_full_quality(item, itemText)
	if not (item.base.weapon or item.base.armour) or not item.base.quality or item.corrupted or item.mirrored
		or (item.quality or 0) >= FULL_QUALITY then
		return nil
	end
	local copy = new("Item"):Item(itemText)
	copy.quality = FULL_QUALITY
	copy:BuildModList()
	return copy
end

-- The item's lines PoB has no calculation for (red in its own item window), so no number here holds them.
-- The skill an item grants is no such line: PoB lists it as a skill. Nor are the item's help text and what a
-- flask or charm says about its use, which PoB takes for mods on an item copied without any.
local NOT_MODS = { "^Grants Skill:", "^Lasts ", "^Consumes %d", "^Currently has ", "^Used when ", "^Used automatically ",
	"^Right click ", "^Place into ", "^Can only be equipped " }
local function is_mod(text)
	for _, pattern in ipairs(NOT_MODS) do
		if text:find(pattern) then return false end
	end
	return true
end

-- Jewel lines that change the passive tree itself. PoB reads them, but trying an item in a socket leaves the tree as it
-- is, so its numbers miss them just the same (and what a Timeless Jewel turns notables into, PoB doesn't know at all).
local CHANGES_TREE = { "can be Allocated", "^Can Allocate Passive Skills", "^Passives in [Rr]adius are Conquered" }
local function changes_tree(line)
	for _, pattern in ipairs(CHANGES_TREE) do
		if line:find(pattern) then return true end
	end
	return false
end

local function uncounted(item)
	local out = {}
	for _, lines in ipairs({ item.enchantModLines, item.runeModLines, item.implicitModLines, item.explicitModLines }) do
		for _, modLine in ipairs(lines) do
			local text = (modLine.extra or changes_tree(modLine.line)) and item:CheckModLineVariant(modLine) and itemLib.formatModLine(modLine, false, true)
			text = text and text:gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", ""):gsub("\n", " ")
			if text and is_mod(text) then
				if text:find("^%l") and out[1] then -- the rest of a mod that takes two lines
					out[#out] = out[#out] .. " " .. text
				else
					table.insert(out, text)
				end
			end
		end
	end
	return out
end

-- What a flask or charm does by itself. PoB's build stats hold none of it, and a worn one's text in the save
-- (unlike the game's copy) doesn't say it either.
local function use_numbers(item)
	local d = item.base.flask and item.flaskData or item.charmData
	return { name = item.name, life = d.lifeTotal, mana = d.manaTotal, instant = d.instantPerc, duration = d.duration,
		used = d.chargesUsed, max = d.chargesMax, buff = item.base.charm and item.base.charm.buff or nil }
end

-- The same for this flask or charm and for each one worn where it could go, and what replacing that one does to damage:
-- The Lethal Draw (a quiver) turns the life flask's recovery into damage.
local function use_compared(item, calcFunc, now)
	local itemsTab, worn = build.itemsTab, {}
	for slotName, slot in pairs(itemsTab.slots) do
		local selItem = itemsTab.items[slot.selItemId]
		if selItem and not slot.nodeId and not slot.inactive and slot.shown() and itemsTab:IsItemValidForSlot(item, slotName) then
			local entry = use_numbers(selItem)
			entry.slot = slotName
			local change = now > 0 and damage_of(calcFunc({ repSlotName = slotName, repItem = item })) / now * 100 - 100 or 0
			entry.damage = math.abs(change) >= 1 and change or nil
			table.insert(worn, entry)
		end
	end
	table.sort(worn, function(a, b) return a.slot < b.slot end)
	return { this = use_numbers(item), worn = worn }
end

-- The strongest flask base of the same kind the character can use, if it recovers clearly more than this one's.
local function better_flask(item)
	local kind = item.base.flask and item.rarity ~= "UNIQUE" and (item.base.flask.life and "life" or "mana")
	local best
	for _, base in pairs(kind and data.itemBases or {}) do
		local amount = base.type == "Flask" and not base.hidden and base.flask[kind]
		if amount and (base.req.level or 0) <= build.characterLevel and amount >= item.base.flask[kind] * 1.25
			and amount > (best and best.amount or 0) then
			best = { name = base.name, amount = amount, mine = item.base.flask[kind], level = base.req.level }
		end
	end
	return best
end

-- Slots this item could go in now (both weapon sets; flask, charm and allocated jewel sockets too), for VISR's
-- "I equipped this" buttons.
local function equip_slots(item)
	local itemsTab = build.itemsTab
	itemsTab:UpdateSockets()
	-- PoB keeps a third weapon set that only a passive unlocks
	local sets = itemsTab:GetWeaponSetCount()
	local out = {}
	for slotName, slot in pairs(itemsTab.slots) do
		local there
		if slot.weaponSet then there = slot.weaponSet <= sets else there = slot.shown() end
		if there and not slot.inactive and itemsTab:IsItemValidForSlot(item, slotName) then
			local selItem = itemsTab.items[slot.selItemId]
			-- (both sets' slots carry the label "Weapon 1"; the slot's name tells them apart)
			table.insert(out, { slot_id = slotName, slot = slot.weaponSet and slotName or slot.label or slotName,
				replacing = selItem and selItem.name or nil })
		end
	end
	table.sort(out, function(a, b) return a.slot_id < b.slot_id end)
	return out
end

-- False for a group without a skill (empty, its gem switched off or unknown): PoB would calculate a bare attack for it.
local function has_skill(group) return (group.displaySkillList or {})[1] ~= nil end

-- The skills of a meta gem and of the gems socketed in it?
local function is_meta(list)
	local first = list[2] and list[1].skillTypes
	return first and first[SkillType.Meta] or false
end

-- PoB shows one skill of a socket group: after an import the first, which for Cast on Critical or Spell Totem is the
-- meta gem and deals nothing itself. Then show the skill socketed in it that does the most damage. True if it changed.
local function show_socketed_skill(calcFunc, group)
	local list = group.displaySkillList or {}
	local shown = group.mainActiveSkill or 1
	if shown ~= 1 or not is_meta(list) then return false end
	local ok, o = pcall(calcFunc, {}, false, nil, true)
	if not ok or damage_of(o) > 0 then return false end
	local best, most = shown, 0
	for i = 2, #list do
		group.mainActiveSkill = i
		ok, o = pcall(calcFunc, {}, false, nil, true)
		if ok and damage_of(o) > most then best, most = i, damage_of(o) end
	end
	group.mainActiveSkill = best
	return best ~= shown
end

-- Item numbers need a skill that does damage. When the one PoB shows does none (a meta gem after an import, an
-- aura), show the skill that does the most, as the check-up does. Once per loaded build and gear.
local SHOWN
local function show_damage_skill()
	if SHOWN then return end
	SHOWN = true
	local skill = build.calcsTab.mainEnv.player.mainSkill
	-- a skill that only misses its weapon stays: the item may be the bow it needs
	if damage_of(build.calcsTab.mainOutput) > 0 or skill and skill.disableReason then return end
	local calcFunc, picked = build.calcsTab:GetMiscCalculator(), build.mainSocketGroup
	local best, bestSkill, most = nil, nil, 0
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		if group.enabled and group.slotEnabled ~= false and group.source ~= "Default Attack" and has_skill(group) then
			build.mainSocketGroup = i
			local shown = group.mainActiveSkill
			show_socketed_skill(calcFunc, group)
			local ok, o = pcall(calcFunc, {}, false, nil, true)
			if ok and damage_of(o) > most then best, bestSkill, most = i, group.mainActiveSkill, damage_of(o) end
			group.mainActiveSkill = shown
		end
	end
	build.mainSocketGroup = best or picked
	if best then
		build.skillsTab.socketGroupList[best].mainActiveSkill = bestSkill
		build.buildFlag = true
		runCallback("OnFrame")
	end
end

-- All Spectres share one skill in PoB, which is named after the last of them (Companions too): take this one's monster.
local function skill_name()
	local skill = build.calcsTab.mainEnv and build.calcsTab.mainEnv.player.mainSkill
	local name = skill and skill.activeEffect and skill.activeEffect.grantedEffect and skill.activeEffect.grantedEffect.name
	local monster = skill and skill.minion and skill.minion.minionData and skill.minion.minionData.name
	local kind = name and monster and (name:match("^Spectre: ") or name:match("^Companion: "))
	return kind and kind .. monster or name
end

local KEY_STATS = { "Life", "EnergyShield", "Mana", "Spirit", "FireResist", "ColdResist", "LightningResist",
	"ChaosResist", "Evasion", "Armour", "TotalEHP", "FullDPS", "CombinedDPS", "Str", "Dex", "Int" }

-- PoB renumbers the skill groups when a swapped item takes its skill along or brings one (every wand does). VISR knows a
-- group by its place in the save; those that aren't in it come after.
local PLACES
local function number_groups()
	for _, group in ipairs(build.skillsTab.socketGroupList) do
		if not group.visrPlace then
			PLACES = PLACES + 1
			group.visrPlace = PLACES
		end
	end
end

local function index_of(place)
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		if group.visrPlace == place then return i end
	end
end

-- Put items into slots of the loaded build (VISR's "I equipped this", until the next PoB import)
-- and recalculate. swapsJson: [{"slot": "Ring 1", "item": "<item text>"}, ...]
function visr_equip(swapsJson)
	local swaps = require("dkjson").decode(swapsJson) or {}
	local itemsTab = build.itemsTab
	local done, failed = {}, {}
	for _, s in ipairs(swaps) do
		local item = new("Item"):Item(s.item)
		local slot = itemsTab.slots[s.slot]
		if item and item.base and slot and itemsTab:IsItemValidForSlot(item, s.slot) then
			itemsTab:AddItem(item, true)
			slot:SetSelItemId(item.id)
			table.insert(done, { slot = s.slot, name = item.name })
		else
			table.insert(failed, s.slot)
		end
	end
	itemsTab:PopulateSlots()
	build.buildFlag = true
	runCallback("OnFrame")
	number_groups()
	SHOWN = nil
	local out, stats = build.calcsTab.mainOutput or {}, {}
	for _, k in ipairs(KEY_STATS) do
		if type(out[k]) == "number" then stats[k] = out[k] end
	end
	stats.CombinedDPS = damage_of(out)
	return { equipped = done, failed = failed, stats = stats }
end

-- PoB gives up on a save it can't open (a newer passive tree or format, a damaged file) but keeps the last
-- build's numbers, and its message box can stop the next save from loading: clear it, and say it failed.
function visr_load(xmlText)
	VISR_SETUP, SHOWN = nil, nil
	local main = __mainObject__.main
	while main.popups[1] do main:ClosePopup() end
	__mainObject__.promptMsg = nil
	loadBuildFromXML(xmlText, "VISR")
	if main.mode ~= "BUILD" or build.targetVersion ~= liveTargetVersion or __mainObject__.promptMsg then
		build.treeTab = nil -- half loaded, it stops the next save from loading
		return { ok = false }
	end
	PLACES = 0
	number_groups()
	-- PoB remembers what a Time-Lost jewel gives the passives in its radius, and after a change of jewel the first
	-- passive still gets the old one's (buildModListForNode, 0.28.1): the numbers were partly the last jewel's.
	local calcs = build.calcsTab.calcs
	local nodeList = calcs.buildModListForNodeList
	calcs.buildModListForNodeList = function(env, ...)
		GlobalCache.cachedData[env.mode].radiusJewelData = nil
		return nodeList(env, ...)
	end
	local out = build.calcsTab.mainOutput or {}
	return { ok = build.calcsTab.mainOutput ~= nil, level = build.characterLevel, mainSkill = skill_name(),
		life = out.Life, es = out.EnergyShield, dps = out.FullDPS or out.CombinedDPS or out.TotalDPS }
end

-- Rage, and stages, stacks and the like of the build's own skills, that PoB counts as 0 until the player types a number
-- (e.g. "# of Wind Dancer Stacks"): the build now and with the most it can have. Settings without a maximum
-- (overkill damage, say) are left out, and so are those that change neither damage nor defences.
local PLENTY = 1000
local STAGES -- PoB's settings that count something for one skill or support, and Rage
local RAGE = "multiplierRage"

local function same_vitals(a, b)
	local function near(x, y) return math.abs((x or 0) - (y or 0)) <= 1e-6 * math.max(1, math.abs(x or 0)) end
	if not near(a.dps, b.dps) or not near(a.ehp, b.ehp) then return false end
	for _, t in ipairs(HIT_TYPES) do
		if not near(a.hits[t], b.hits[t]) then return false end
	end
	return true
end

local function is_unset(var)
	local tab = build.configTab
	local control, set = tab.varControls[var], tab.configSets[tab.activeConfigSetId]
	return control and control:IsShown() and not set.input[var] and (set.placeholder[var] or 0) == 0
end

local function unset_stages()
	if not STAGES then
		STAGES = {}
		for _, o in ipairs(LoadModule("Modules/ConfigOptions")) do
			if (o.ifSkill or o.var == RAGE) and (o.type == "count" or o.type == "countAllowZero") then table.insert(STAGES, o) end
		end
	end
	local tab, calcFunc, out = build.configTab, nil, {}
	for _, o in ipairs(STAGES) do
		if is_unset(o.var) then
			local set = tab.configSets[tab.activeConfigSetId]
			calcFunc = calcFunc or build.calcsTab:GetMiscCalculator()
			local function at(n)
				set.input[o.var] = n
				tab:BuildModList()
				return vitals(calcFunc({}, false))
			end
			local ok, found = pcall(function()
				local now, most = at(nil), at(PLENTY)
				if same_vitals(now, most) or not same_vitals(at(PLENTY / 2), most) then return nil end
				local low, high = 0, 1 -- the smallest number that does as much as plenty
				while not same_vitals(at(high), most) do low, high = high, high * 2 end
				while high - low > 1 do
					local mid = math.floor((low + high) / 2)
					if same_vitals(at(mid), most) then high = mid else low = mid end
				end
				return { setting = o.label:gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", ""):gsub("%s*:%s*$", ""), most = high, now = now, full = most }
			end)
			set.input[o.var] = nil
			tab:BuildModList()
			if ok and found then table.insert(out, found) end
		end
	end
	return out
end

-- "...during any Flask Effect", "...against Immobilised Enemies": PoB counts such a condition as not met until the
-- player ticks it, so the line does nothing in its numbers. Charges are the same, and until a distance is typed in the
-- enemy stands 2 metres away, so "further than 6m" does nothing and "within 2m" always counts, also for an archer.
-- An item's lines by the settings they depend on:
-- { name, vars = { setting = value }, lines = { text }, mods = { [PoB's line] = true } } for each group of settings.
local CONDITIONS -- PoB's tick boxes, by what they switch on
local DISTANCE, FAR = "enemyDistance", 60 -- in PoB's tenths of a metre: "further than 6m" starts here

-- The settings a mod's tag waits for, with the value that meets it (for "within 2m": the one that doesn't).
local function settings_for(tag)
	local out = {}
	local actor = tag.type == "Condition" and "player" or tag.type == "ActorCondition" and tag.actor
	for _, cond in ipairs(actor and not tag.neg and (tag.varList or { tag.var }) or {}) do
		if CONDITIONS[actor .. cond] then out[CONDITIONS[actor .. cond]] = true end
	end
	if tag.type == "MultiplierThreshold" and tag.var == DISTANCE then out[DISTANCE] = FAR end
	local charge = (tag.type == "Multiplier" or tag.type == "MultiplierThreshold") and not tag.actor and (tag.var or ""):match("(%u%l+)Charge$")
	if charge == "Power" or charge == "Frenzy" or charge == "Endurance" then out["use" .. charge .. "Charges"] = true end
	return out
end

local function unmet_lines(item)
	if not CONDITIONS then
		CONDITIONS = { enemyArmourFullyBroken = "conditionEnemyArmourBroken" }
		for _, o in ipairs(LoadModule("Modules/ConfigOptions")) do
			if o.type == "check" then -- "conditionEnemyShocked", "conditionShapeshifted": some say it only in their name
				local enemy, player = o.var:match("^conditionEnemy(%u%w+)$"), o.var:match("^condition(%u%w+)$")
				if player then CONDITIONS[enemy and "enemy" .. enemy or "player" .. player] = o.var end
			end
			for actor, conds in pairs(o.type == "check" and { player = o.ifCond, enemy = o.ifEnemyCond } or {}) do
				for _, cond in ipairs(type(conds) == "table" and conds or { conds }) do
					CONDITIONS[actor .. cond] = CONDITIONS[actor .. cond] or o.var
				end
			end
		end
	end
	local input, out = build.configTab.configSets[build.configTab.activeConfigSetId].input, {}
	local groups = {}
	for _, lines in ipairs({ item.enchantModLines, item.runeModLines, item.implicitModLines, item.explicitModLines }) do
		for _, modLine in ipairs(lines) do
			local text = item:CheckModLineVariant(modLine) and itemLib.formatModLine(modLine, false, true)
			local vars, names = {}, {}
			for _, mod in ipairs(text and modLine.modList or {}) do
				for _, tag in ipairs(mod) do
					for var, value in pairs(settings_for(tag)) do
						if input[var] == nil and not vars[var] then
							vars[var] = value
							table.insert(names, var)
						end
					end
				end
			end
			if names[1] then
				table.sort(names)
				local key = table.concat(names, " ")
				if not groups[key] then
					groups[key] = { name = key, vars = vars, lines = {}, mods = {} }
					table.insert(out, groups[key])
				end
				groups[key].mods[modLine] = true
				table.insert(groups[key].lines, (text:gsub("%^x%x%x%x%x%x%x", ""):gsub("%^%d", ""):gsub("\n", " ")))
			end
		end
	end
	return out
end

-- The item without those lines, to tell what they do from what the condition does for the rest of the build.
local function without_lines(item, name)
	local copy = new("Item"):Item(item:BuildRaw())
	for _, unmet in ipairs(unmet_lines(copy)) do
		for modLine in pairs(unmet.name == name and unmet.mods or {}) do
			for _, lines in ipairs({ copy.enchantModLines, copy.runeModLines, copy.implicitModLines, copy.explicitModLines }) do
				for i = #lines, 1, -1 do
					if lines[i] == modLine then table.remove(lines, i) end
				end
			end
		end
	end
	copy:BuildModList()
	return copy
end

-- Runs fn with settings the player hasn't touched filled in, and empties them again.
local function with_settings(vars, fn)
	local tab = build.configTab
	local input = tab.configSets[tab.activeConfigSetId].input
	for var, value in pairs(vars) do input[var] = value end
	tab:BuildModList()
	pcall(fn)
	for var in pairs(vars) do input[var] = nil end
	tab:BuildModList()
end

local function percent(new, old) return old > 0 and new / old * 100 - 100 or 0 end

-- What a change does to damage and hit pool in PoB's numbers and with those settings, or nil if that's the same.
local function while_met(vars, old, new, metOld, metNew)
	local out
	for _, k in ipairs({ "dps", "ehp" }) do
		local without, with = percent(new[k], old[k]), percent(metNew[k], metOld[k])
		if math.abs(with - without) >= 1 then
			out = out or { distance = vars[DISTANCE] and FAR / 10 or nil }
			out[k] = { without = without, with = with }
		end
	end
	return out
end

-- Each slot's change in damage and hit pool while such a line works, where that makes a difference: for the lines of
-- the item and of the one it replaces.
local function add_conditions(results, item, calcFunc, now)
	local found = {}
	for i, r in ipairs(results) do
		local worn = build.itemsTab.items[build.itemsTab.slots[r.slot_id].selItemId]
		for key, it in pairs({ this = item, worn = worn }) do
			for _, unmet in ipairs(unmet_lines(it)) do
				found[unmet.name] = found[unmet.name] or { vars = unmet.vars, slots = {} }
				local slots = found[unmet.name].slots
				slots[i] = slots[i] or {}
				local without = without_lines(it, unmet.name)
				slots[i][key] = { lines = unmet.lines, without = without, -- "within 2m" works in PoB's own numbers, not further away
					counts = not same_vitals(key == "this" and r.vitals or now, vitals(calcFunc({ repSlotName = r.slot_id, repItem = without }))) }
			end
		end
	end
	local names = {}
	for name in pairs(found) do table.insert(names, name) end
	table.sort(names)
	for _, name in ipairs(names) do
		local slots = found[name].slots
		with_settings(found[name].vars, function()
			local base = vitals(calcFunc({}))
			for i, r in ipairs(results) do
				if slots[i] then
					local met = vitals(calcFunc({ repSlotName = r.slot_id, repItem = item }))
					local entry = while_met(found[name].vars, now, r.vitals, base, met)
					local function lines(key, with)
						local s = slots[i][key]
						return s and (s.counts or not same_vitals(with, vitals(calcFunc({ repSlotName = r.slot_id, repItem = s.without })))) and s.lines or nil
					end
					if entry then entry.this, entry.worn = lines("this", met), lines("worn", base) end
					if entry and (entry.this or entry.worn) then
						r.conditions = r.conditions or {}
						table.insert(r.conditions, entry)
					end
				end
			end
		end)
	end
end

-- Rage gives 1% more attack damage a point, so with PoB's 0 an item that raises its maximum (or is what gives it)
-- seems to do nothing: each slot's change in damage at full Rage too, where that makes a difference.
local function add_full_rage(results, item, calcFunc, now)
	if build.configTab.configSets[build.configTab.activeConfigSetId].input[RAGE] then return end
	with_settings({ [RAGE] = PLENTY }, function()
		local base = calcFunc({})
		local full, most = damage_of(base), base.MaximumRage or 0
		if now <= 0 or full <= 0 then return end
		for _, r in ipairs(results) do
			local output = calcFunc({ repSlotName = r.slot_id, repItem = item })
			local without, with = percent(r.vitals.dps, now), percent(damage_of(output), full)
			if math.abs(with - without) >= 1 then
				r.rage = { max_before = most, max_after = output.MaximumRage or 0, without = without, with = with }
			end
		end
	end)
end

function visr_compare(itemText)
	local item = new("Item"):Item(itemText)
	if not item or not item.base then
		return { error = "Path of Building couldn't read this item" }
	end
	show_damage_skill()
	local itemsTab = build.itemsTab
	local calcFunc, calcBase = build.calcsTab:GetMiscCalculator()
	local finished = with_full_quality(item, itemText)
	local res = { name = item.name, results = {}, skill = damage_of(calcBase) > 0 and skill_name() or nil, equip_slots = equip_slots(item), vitals = vitals(calcBase),
		uncounted = uncounted(item), use = (item.base.flask or item.base.charm) and use_compared(item, calcFunc, damage_of(calcBase)) or nil }
	if item.base.flask then
		local output = calcFunc({ toggleFlask = item })
		table.insert(res.results, { slot = "Flask", action = build.calcsTab.mainEnv.flasks[item] and "deactivating" or "using",
			changes = stat_changes(calcBase, output) })
	elseif item.base.charm then
		local output = calcFunc({ toggleCharm = item })
		table.insert(res.results, { slot = "Charm", action = "using", changes = stat_changes(calcBase, output) })
	else
		itemsTab:UpdateSockets()
		local weaponSet = build.calcsTab.mainEnv and build.calcsTab.mainEnv.weaponSet or itemsTab.activeItemSet.weaponSet
		local names = {}
		for slotName, slot in pairs(itemsTab.slots) do
			if itemsTab:IsItemValidForSlot(item, slotName) and not slot.inactive
				and (not slot.weaponSet or slot.weaponSet == weaponSet) and (slot.weaponSet or slot.shown()) then
				table.insert(names, slotName)
			end
		end
		table.sort(names)
		local rage = calcBase.MaximumRage -- only there when the build gains Rage
		for _, slotName in ipairs(names) do
			local slot = itemsTab.slots[slotName]
			local selItem = itemsTab.items[slot.selItemId]
			local output = calcFunc({ repSlotName = slotName, repItem = item })
			local vit = vitals(output) -- before the next calculation
			rage = rage or output.MaximumRage
			local quality = finished and stat_changes(output, calcFunc({ repSlotName = slotName, repItem = finished })) or nil
			table.insert(res.results, { slot = slot.label or slotName, slot_id = slotName,
				replacing = selItem and selItem.name or nil, changes = stat_changes(calcBase, output), vitals = vit, quality = quality,
				lost = selItem and uncounted(selItem) or nil })
		end
		if rage then add_full_rage(res.results, item, calcFunc, res.vitals.dps) end
		add_conditions(res.results, item, calcFunc, res.vitals)
	end
	return res
end

-- What each equipped item adds to the build: the build with that item vs the same slot holding a
-- plain (no-mod) copy of its base. Small numbers mean a weak slot, i.e. the next upgrade target.
function visr_gear_report()
	show_damage_skill()
	local itemsTab = build.itemsTab
	itemsTab:UpdateSockets()
	local calcFunc, calcBase = build.calcsTab:GetMiscCalculator()
	local weaponSet = build.calcsTab.mainEnv and build.calcsTab.mainEnv.weaponSet or itemsTab.activeItemSet.weaponSet
	local out, use = {}, {}
	for slotName, slot in pairs(itemsTab.slots) do
		local item = itemsTab.items[slot.selItemId]
		if item and item.base and (item.base.flask or item.base.charm) and not slot.nodeId and not slot.inactive and slot.shown() then
			local entry = use_numbers(item)
			entry.slot_id, entry.better = slotName, better_flask(item)
			table.insert(use, entry)
		elseif item and not slot.inactive and item.base
			and (not slot.weaponSet or slot.weaponSet == weaponSet) and (slot.weaponSet or slot.shown()) then
			local blank = new("Item"):Item("Rarity: NORMAL\n" .. (item.baseName or item.base.name or ""))
			local entry = { slot = slot.label or slotName, slot_id = slotName, name = item.name, rarity = item.rarity, uncounted = uncounted(item) }
			if blank and blank.base then
				blank.quality = item.quality -- so that only the mods differ
				blank:BuildModList()
				-- calcBase = the build as it is; output = the slot with the plain base. Report what the
				-- item's mods are worth, so flip the direction: before = plain base, after = this item.
				local output = calcFunc({ repSlotName = slotName, repItem = blank })
				entry.adds = stat_changes(output, calcBase)
				local plain, now = vitals(output), vitals(calcBase)
				for _, unmet in ipairs(unmet_lines(item)) do
					local without = { repSlotName = slotName, repItem = without_lines(item, unmet.name) }
					local counts = not same_vitals(now, vitals(calcFunc(without)))
					with_settings(unmet.vars, function()
						local metNow = vitals(calcFunc({}))
						local met = while_met(unmet.vars, plain, now, vitals(calcFunc({ repSlotName = slotName, repItem = blank })), metNow)
						if met and (counts or not same_vitals(metNow, vitals(calcFunc(without)))) then
							met.this = unmet.lines
							entry.conditions = entry.conditions or {}
							table.insert(entry.conditions, met)
						end
					end)
				end
			end
			table.insert(out, entry)
		end
	end
	table.sort(out, function(a, b) return a.slot_id < b.slot_id end)
	return { slots = out, use = use, unset = unset_stages() }
end

-- ---------------------------------------------------------------------------------------------- check-up
-- The build check-up asks the same few numbers after every change it tries. Everything below leaves the
-- loaded build as it found it, apart from visr_checkup's own setup (which visr_load clears again).

VISR_SETUP = nil -- which check-up the loaded build is prepared for

local function round(v) return math.floor(v + 0.5) end

local function check_setup(arg)
	if VISR_SETUP ~= arg.setup then
		error("VISR: another check used Path of Building in between", 0)
	end
end

local CHECK_STATS = { "Life", "LifeUnreserved", "EnergyShield", "Ward", "Mana", "ManaUnreserved", "SpiritUnreserved", "Armour", "Evasion",
	"FireResist", "ColdResist", "LightningResist", "ChaosResist", "FireResistTotal", "ColdResistTotal",
	"LightningResistTotal", "ChaosResistTotal",
	"PhysicalDamageReduction", "EvadeChance", "MeleeEvadeChance", "ProjectileEvadeChance", "DeflectChance", "EffectiveBlockChance",
	"LifeRegenRecovery", "NetLifeRegen", "LifeLeechGainRate", "EnergyShieldRegenRecovery", "NetEnergyShieldRegen", "EnergyShieldLeechGainRate",
	"ManaRegenRecovery", "ManaLeechGainRate", "ManaCost", "ManaPerSecondCost", "LifeCost", "HitChance", "CritChance", "CritMultiplier", "Speed",
	"Cooldown", "AverageHit", "AverageDamage", "TotalDPS", "TotalDotDPS", "CombinedDPS", "StunThreshold",
	"Str", "Dex", "Int", "ReqStr", "ReqDex", "ReqInt" }

-- Supports of a projectile attack are measured with the enemy 6 metres away, unless the player typed a distance in: at PoB's
-- 2 metres Longshot adds nothing and Close Combat a lot. Returns the distance in metres, or nil when PoB's own counts.
local function at_range(fn, skill)
	skill = skill or build.calcsTab.mainEnv.player.mainSkill
	local flags = skill and skill.activeEffect and skill.activeEffect.statSet and skill.activeEffect.statSet.skillFlags or {}
	if flags.projectile and flags.attack and not flags.melee
		and build.configTab.configSets[build.configTab.activeConfigSetId].input[DISTANCE] == nil then
		with_settings({ [DISTANCE] = FAR }, fn)
		return FAR / 10
	end
	fn()
end

local function has_support(group)
	for _, gem in ipairs(group.gemList) do
		local effect = gem.gemData and gem.gemData.grantedEffect or gem.grantedEffect
		if effect and effect.support and gem.enabled then return true end
	end
end

-- Every skill that does damage, to choose from; the basic attack only when it has supports
local function damage_skills(calcFunc)
	local picked, out = build.mainSocketGroup, {}
	for i, group in ipairs(build.skillsTab.socketGroupList) do
		if group.enabled and group.slotEnabled ~= false and has_skill(group) and (group.source ~= "Default Attack" or has_support(group)) then
			build.mainSocketGroup = i
			local shown = group.mainActiveSkill
			show_socketed_skill(calcFunc, group)
			-- in a meta gem's group, the skill that was measured: VISR's own pick or the player's in PoB
			local list = group.displaySkillList
			local socketed = is_meta(list) and list[group.mainActiveSkill] and list[group.mainActiveSkill].activeEffect.grantedEffect.name
			local ok, o = pcall(calcFunc, {}, false, nil, true)
			if ok and damage_of(o) > 0 then
				table.insert(out, { group = group.visrPlace, dps = damage_of(o), dot = dot_of(o), basic = group.source == "Default Attack", shown = group.mainActiveSkill,
					name = socketed or i == picked and skill_name() or group.displayLabel and group.displayLabel:gsub("%^%x", "") or nil })
			end
			group.mainActiveSkill = shown
		end
	end
	build.mainSocketGroup = picked
	return out
end

-- How it stands. arg: { setup = any text that names this check, penalty = resistance penalty or nil,
-- level = enemy level or nil, group = place of the socket group to look at or nil (PoB's main skill) }
function visr_checkup(argJson)
	local arg = require("dkjson").decode(argJson)
	local groups = build.skillsTab.socketGroupList
	if arg.penalty and build.configTab.input.resistancePenalty ~= arg.penalty then
		build.configTab.input.resistancePenalty = arg.penalty
		build.configTab:BuildModList()
	end
	local asked = arg.group and index_of(arg.group)
	if asked then build.mainSocketGroup = asked end
	build.buildFlag = true
	runCallback("OnFrame")
	VISR_SETUP = arg.setup
	-- only for a group that was asked for: otherwise VISR picks the skill with the most damage when this one has none
	if asked and show_socketed_skill(build.calcsTab:GetMiscCalculator(), groups[asked]) then
		build.buildFlag = true
		runCallback("OnFrame")
	end

	local env, out = build.calcsTab.mainEnv, build.calcsTab.mainOutput
	local calcFunc = build.calcsTab:GetMiscCalculator()
	local res = { vitals = vitals(out), stats = {}, skill = skill_name(), group = (groups[build.mainSocketGroup] or {}).visrPlace or 0, skills = {}, supports = {},
		off = env.player.mainSkill and env.player.mainSkill.disableReason }
	for _, k in ipairs(CHECK_STATS) do
		local v = out[k]
		if type(v) == "number" and v == v and v < math.huge and v > -math.huge then res.stats[k] = v end
	end

	for _, t in ipairs({ "Fire", "Cold", "Lightning", "Chaos" }) do
		local db, key = env.player.modDB, t .. "ResistMax"
		res.stats[key] = db:Override(nil, key) or math.min(data.misc.MaxResistCap, db:Sum("BASE", nil, key, t ~= "Chaos" and "ElementalResistMax" or nil))
	end

	-- PoB's standard enemy: one hit, all its damage types together (chaos counts for 1/2.5 of the others).
	local level = math.max(1, math.min(arg.level or env.enemyLevel or build.characterLevel, #data.monsterDamageTable))
	local whole = data.monsterDamageTable[level] * 1.5 * (4 + 1 / 2.5)
	res.enemy = { level = level, normal = round(whole * data.misc.normalEnemyDPSMult), boss = round(whole * data.misc.stdBossDPSMult),
		endgame = round(whole * data.misc.pinnacleBossDPSMult) }

	local picked = build.mainSocketGroup
	res.skills = damage_skills(calcFunc)

	res.unset = unset_stages()

	-- What each support of this skill adds: the skill without it
	res.dps = damage_of(calcFunc({}, false, nil, true))
	local group = groups[picked]
	res.supports_range = at_range(function()
		res.supports_dps = damage_of(calcFunc({}, false, nil, true))
		for i, gem in ipairs(group and group.gemList or {}) do
			local effect = gem.gemData and gem.gemData.grantedEffect or gem.grantedEffect
			if effect and effect.support and gem.enabled then
				gem.enabled = false
				local ok, o = pcall(calcFunc, {}, false, nil, true)
				gem.enabled = true
				if ok then table.insert(res.supports, { gem = i, name = effect.name or gem.nameSpec, without = damage_of(o) }) end
			end
		end
	end)
	return res
end

-- Other gear in a slot. arg: { setup, tries = [{ slot = "Gloves", item = "<item text>" }, ...] }
function visr_try_items(argJson)
	local arg = require("dkjson").decode(argJson)
	check_setup(arg)
	local calcFunc, out = build.calcsTab:GetMiscCalculator(), {}
	for i, t in ipairs(arg.tries) do
		local item, got = new("Item"):Item(t.item), false
		if item and item.base and build.itemsTab.slots[t.slot] then
			local ok, o = pcall(calcFunc, { repSlotName = t.slot, repItem = item }, false)
			got = ok and vitals(o) or false
		end
		out[i] = got
	end
	return { results = out }
end

-- The shown skill's damage with another support in one of its sockets (or, past the last gem, in a free one).
local function with_support(calcFunc, group, at, name)
	local old = group.gemList[at]
	group.gemList[at] = { nameSpec = name, level = 1, quality = 0, enabled = true, enableGlobal1 = true, enableGlobal2 = true, count = 1 }
	local ok, o = pcall(function()
		build.skillsTab:ProcessSocketGroup(group)
		return calcFunc({}, false, nil, true)
	end)
	local dps = ok and not group.gemList[at].errMsg and damage_of(o) or false
	group.gemList[at] = old
	return dps
end

-- Another support in one of the skill's sockets. arg: { setup, gem = place in the group, names = [...] }
function visr_try_supports(argJson)
	local arg = require("dkjson").decode(argJson)
	check_setup(arg)
	local calcFunc, out = build.calcsTab:GetMiscCalculator(), {}
	local group = build.skillsTab.socketGroupList[build.mainSocketGroup]
	if not (group and group.gemList[arg.gem]) then return { results = out } end
	at_range(function()
		for i, name in ipairs(arg.names) do out[i] = with_support(calcFunc, group, arg.gem, name) end
	end)
	build.skillsTab:ProcessSocketGroup(group)
	return { results = out }
end

function visr_damage_skills()
	return { skills = damage_skills(build.calcsTab:GetMiscCalculator()) }
end

-- For gem advice: a skill's damage with each of these supports, on the build as it is loaded.
-- arg: { group, shown, tries = [{ name, at = the place of the gem it replaces, or none for a free socket }] }
function visr_support_gains(argJson)
	local arg = require("dkjson").decode(argJson)
	local calcFunc, out = build.calcsTab:GetMiscCalculator(), {}
	local at, picked = index_of(arg.group), build.mainSocketGroup
	local group = build.skillsTab.socketGroupList[at]
	local shown, now = group.mainActiveSkill, 0
	build.mainSocketGroup, group.mainActiveSkill = at, arg.shown
	local ok, err = pcall(at_range, function()
		now = damage_of(calcFunc({}, false, nil, true))
		for i, t in ipairs(arg.tries) do out[i] = with_support(calcFunc, group, t.at or #group.gemList + 1, t.name) end
	end, (group.displaySkillList or {})[arg.shown])
	build.mainSocketGroup, group.mainActiveSkill = picked, shown
	build.skillsTab:ProcessSocketGroup(group)
	if not ok then error(err, 0) end
	return { now = now, results = out }
end

-- Notable passives within reach (keystones change how you play, so they're no quick fix). arg: { setup, points = most points one may cost,
-- first, count = which of them to try now }. Without results, there are no more.
function visr_try_passives(argJson)
	local arg = require("dkjson").decode(argJson)
	check_setup(arg)
	local calcFunc, ids, out = build.calcsTab:GetMiscCalculator(), {}, {}
	for id, node in pairs(build.spec.nodes) do
		if not node.alloc and node.path and node.pathDist and node.pathDist > 0 and node.pathDist <= arg.points
			and not node.ascendancyName and node.type == "Notable" then
			table.insert(ids, id)
		end
	end
	table.sort(ids)
	for i = arg.first, math.min(arg.first + arg.count - 1, #ids) do
		local node, add = build.spec.nodes[ids[i]], {}
		for _, step in pairs(node.path) do add[step] = true end
		local ok, o = pcall(calcFunc, { addNodes = add }, false)
		if ok then
			local v = vitals(o)
			v.id, v.name, v.points, v.text = ids[i], node.dn, node.pathDist, node.sd
			out[#out + 1] = v
		else
			out[#out + 1] = false
		end
	end
	return { results = out }
end
