-- VISR's bridge into Path of Building 2's own calculations (runs inside PoB's headless mode).
-- visr_load(xml) loads the player's build; visr_compare(itemText) reports what equipping the item
-- (or toggling a flask/charm) changes, using PoB's display stats exactly like its item tooltips.

local function stat_changes(base, new)
	local out = {}
	local player = build.calcsTab.mainEnv.player
	local flags = player.mainSkill and player.mainSkill.activeEffect and player.mainSkill.activeEffect.statSet
		and player.mainSkill.activeEffect.statSet.skillFlags or {}
	for _, sd in ipairs(build.displayStats) do
		if sd.stat and (not sd.flag or flags[sd.flag]) and not sd.childStat and sd.stat ~= "SkillDPS" then
			local v1, v2 = new[sd.stat] or 0, base[sd.stat] or 0
			local diff = v1 - v2
			if sd.stat == "FullDPS" and not new[sd.stat] then diff = 0 end
			if type(v1) == "number" and type(v2) == "number" and (diff > 0.001 or diff < -0.001)
				and (not sd.condFunc or sd.condFunc(v1, new) or sd.condFunc(v2, base)) then
				local mult = (sd.pc or sd.mod) and 100 or 1
				local pct = nil
				if sd.compPercent and v1 ~= 0 and v2 ~= 0 then pct = v1 / v2 * 100 - 100 end
				table.insert(out, { label = (sd.label or sd.stat):gsub("%^%x", ""), stat = sd.stat,
					before = v2 * mult, after = v1 * mult, diff = diff * mult, pct = pct,
					better = (sd.lowerIsBetter and diff < 0) or (not sd.lowerIsBetter and diff > 0) })
			end
		end
	end
	return out
end

-- Slots this item could go in now (both weapon sets; flask and charm slots too), for VISR's
-- "I equipped this" buttons.
local function equip_slots(item)
	local itemsTab = build.itemsTab
	local out = {}
	for slotName, slot in pairs(itemsTab.slots) do
		if not slot.nodeId and itemsTab:IsItemValidForSlot(item, slotName) and not slot.inactive
			and (slot.weaponSet or slot.shown()) then
			local selItem = itemsTab.items[slot.selItemId]
			table.insert(out, { slot_id = slotName, slot = slot.label or slotName,
				replacing = selItem and selItem.name or nil })
		end
	end
	table.sort(out, function(a, b) return a.slot_id < b.slot_id end)
	return out
end

local KEY_STATS = { "Life", "EnergyShield", "Mana", "Spirit", "FireResist", "ColdResist", "LightningResist",
	"ChaosResist", "Evasion", "Armour", "TotalEHP", "FullDPS", "CombinedDPS", "Str", "Dex", "Int" }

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
			item:NormaliseQuality()
			item:BuildModList()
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
	local out, stats = build.calcsTab.mainOutput or {}, {}
	for _, k in ipairs(KEY_STATS) do
		if type(out[k]) == "number" then stats[k] = out[k] end
	end
	return { equipped = done, failed = failed, stats = stats }
end

function visr_load(xmlText)
	loadBuildFromXML(xmlText, "VISR")
	local out = build.calcsTab.mainOutput or {}
	local skill = build.calcsTab.mainEnv and build.calcsTab.mainEnv.player.mainSkill
	return { ok = build.calcsTab.mainOutput ~= nil, level = build.characterLevel,
		mainSkill = skill and skill.activeEffect and skill.activeEffect.grantedEffect and skill.activeEffect.grantedEffect.name or nil,
		life = out.Life, es = out.EnergyShield, dps = out.FullDPS or out.CombinedDPS or out.TotalDPS }
end

function visr_compare(itemText)
	local item = new("Item"):Item(itemText)
	if not item or not item.base then
		return { error = "Path of Building couldn't read this item" }
	end
	item:NormaliseQuality()
	item:BuildModList()
	local itemsTab = build.itemsTab
	local calcFunc, calcBase = build.calcsTab:GetMiscCalculator()
	local res = { name = item.name, results = {}, equip_slots = equip_slots(item) }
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
		for _, slotName in ipairs(names) do
			local slot = itemsTab.slots[slotName]
			local selItem = itemsTab.items[slot.selItemId]
			local output = calcFunc({ repSlotName = slotName, repItem = item })
			table.insert(res.results, { slot = slot.label or slotName, slot_id = slotName,
				replacing = selItem and selItem.name or nil, changes = stat_changes(calcBase, output) })
		end
	end
	return res
end

-- What each equipped item adds to the build: the build with that item vs the same slot holding a
-- plain (no-mod) copy of its base. Small numbers mean a weak slot, i.e. the next upgrade target.
function visr_gear_report()
	local itemsTab = build.itemsTab
	local calcFunc, calcBase = build.calcsTab:GetMiscCalculator()
	local weaponSet = build.calcsTab.mainEnv and build.calcsTab.mainEnv.weaponSet or itemsTab.activeItemSet.weaponSet
	local out = {}
	for slotName, slot in pairs(itemsTab.slots) do
		local item = itemsTab.items[slot.selItemId]
		if item and not slot.nodeId and not slot.inactive and item.base and not item.base.flask and not item.base.charm
			and (not slot.weaponSet or slot.weaponSet == weaponSet) and (slot.weaponSet or slot.shown()) then
			local blank = new("Item"):Item("Rarity: NORMAL\n" .. (item.baseName or item.base.name or ""))
			local entry = { slot = slot.label or slotName, slot_id = slotName, name = item.name, rarity = item.rarity }
			if blank and blank.base then
				blank:NormaliseQuality()
				blank:BuildModList()
				-- calcBase = the build as it is; output = the slot with the plain base. Report what the
				-- item's mods are worth, so flip the direction: before = plain base, after = this item.
				local output = calcFunc({ repSlotName = slotName, repItem = blank })
				entry.adds = stat_changes(output, calcBase)
			end
			table.insert(out, entry)
		end
	end
	table.sort(out, function(a, b) return a.slot_id < b.slot_id end)
	return { slots = out }
end
