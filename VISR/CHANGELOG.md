# Changelog

Releases have a version number; builds between releases are named by commit. The start screen and the tray tooltip show which one you're running.

## Unreleased
- **Fix: F2 on a sceptre took your shield or focus off.** Path of Building's weapon list has no sceptres, so it counted one as two-handed: every sceptre looked much worse than it is (the one you hold, checked against itself, lost up to 30% of your effective hit pool), and What next? gave your sceptre the credit for your shield.
- **Fix: F2 could tell you to replace a jewel your passive tree depends on.** Path of Building's numbers for another jewel in that socket leave out what From Nothing, Controlled Metamorphosis and Split Personality let you allocate, and what a Timeless Jewel (Heroic Tragedy, Undying Hate) does to the passives around it. VISR showed only the gains: a plain rare jewel over one of these was an UPGRADE in 8 of 12 test answers, now 0 of 12. F2 names the loss, and What next? no longer says a Timeless Jewel adds "almost nothing".
- **Fix:** What next? now gets the numbers Path of Building does have for Megalomaniac and Voices, instead of "can't put a number on".
- **Fix:** the Check-up listed an empty socket group, or one with its gem switched off, as a skill called "<No active skills>" with the damage of a bare attack.
- **Fix:** Thorns stood among your skills without a name.
- **Fix: "further than 6m" counted for nothing, and "within 2m" always.** Path of Building puts the enemy 2 metres away until you type in a distance, and VISR passed its numbers on without saying so. On a Lightning Arrow build, a quiver whose damage only works beyond 6 m was called a DOWNGRADE in 5 of 8 test answers, and one that only works within 2 m an UPGRADE in 4 of 8; now 0 of 8 each. F2, F3 and What next? get the change at 2 m and at 6 m, and the answers say which is which.
- **Fix:** lines about Chilled, Shocked or Blinded enemies, Fully Broken Armour, being Shapeshifted or your Charges also counted for nothing without a word. F2, F3 and What next? now get the change while they work, as for "during any Flask Effect".
- **Fix: the Check-up told archers to replace Longshot.** For the same reason: at 2 metres it adds nothing. Supports of projectile attacks are now compared with enemies 6 metres away, where Longshot II adds 27% on our Lightning Arrow test build, and Close Combat is no longer offered for what it does up close.
- **Fix:** **If it lands** on F3 left out the same two: it now adds, for example, "but +7% damage with enemies 6 m away".
- **Fix:** when F3 couldn't get an answer, opening a choice such as the budget and going back left the page empty. The reason and **Try again** now stay.
- **Fix: lines that only work at times counted for nothing.** Path of Building takes a condition such as "during any Flask Effect", "while Leeching" or "when on Full Life" as not met until you tick it, so VISR's numbers left such a line out without a word: a ring with 15% elemental penetration during flask effects showed no damage gain on a Lightning Arrow build, while it's worth +27% whenever a flask is active. F2, F3 and What next? now name the line and give the change with it, also when the item you'd replace has one.
- **Fix:** with a misspelt `model` in config.json, or one your plan doesn't include, VISR only said "Try again". It now says which setting to change.
- **Fix: a follow-up could show the wrong verdict.** When a follow-up failed and you pressed **Try again**, the red "CLAUDE LIMIT REACHED" or "ANSWER CUT OFF" stayed above the good answer. And when one follow-up had changed the verdict, the first verdict came back after the next one if you had opened another page, such as Gear or History.
- **Fix: after "I equipped this", Claude was told your Full DPS is 0.** Path of Building's Full DPS stays 0 until you tick a skill for it. VISR now passes on the DPS of your main skill in that case.
- **Fix:** when Claude couldn't answer, VISR sometimes (5 of 60 tries) missed the reason in Claude Code's error text and said "SOMETHING WENT WRONG" instead.
- **Fix:** a key or token in Claude Code's own error text is now blanked in the window and visr.log even when the text is cut in the middle of it.
- **Fix: Time-Lost jewels got part of the previous jewel's numbers.** After a change of jewel, Path of Building still gives one passive in the radius what the last jewel granted, so checking two jewels one after the other mixed them up: in a test with two passives in the radius, a jewel worth +3.4% damage showed +2.0%, and one worth nothing showed +1.4%.
- **Fix: Rage counted for nothing.** Each point of Rage gives 1% more attack damage, but Path of Building counts it as 0 until you type a number in, so VISR told Claude that +18 to Maximum Rage does nothing for your damage. A talisman with 11% more damage at full Rage was called a DOWNGRADE in 8 of 8 test answers; now in 0 of 8. F2 and F3 give the change at full Rage too, also for an item that is your only source of Rage, and the Check-up and What next? say how much damage your Rage adds.
- **Fix: item checks said nothing about damage when your skill sits in a meta gem.** After an import, Path of Building shows Cast on Critical itself, which deals none, so F2 on an amulet with +3 to Spell Skills left out that your Comet hits 53% harder. F2, F3 and What next? now measure the skill that does the most damage in that case, as the Check-up does. F2 and F3 also tell Claude which skill the damage figures are for.
- **Fix:** F2 and F3 gave Claude your free Spirit, life and mana twice under one name, once as a percentage without a % sign.
- **Fix: on minion builds, item checks left out what your minions gain.** Path of Building works out your minions' damage and life, but VISR passed on only your own. A sceptre that gives 46% more minion damage for a little Spirit was called a DOWNGRADE in 4 of 6 test answers; now in 0 of 6, and the answers name the damage. F3 also suggests goals for a minion sceptre, where it had none, and What next? sees what each item does for your minions.
- **I equipped this now works for jewels.** The link was missing under a jewel's answer, so VISR kept comparing new jewels with the one you had taken out until your next import. There's now one per jewel socket, with the jewel in it, and Path of Building's numbers follow. **Gear** lists your jewels and empty sockets too.
- **Fix:** **Create build profile** told Claude that a skill inside a meta gem, such as a Comet in Cast on Critical, was a support.
- **Fix:** the Check-up said "add Adds 2 to 44 Lightning damage to Attacks".
- **Fix: skills inside a meta gem (Cast on Critical, Spell Totem, Blasphemy, Invocations and others) were left out.** Path of Building saves a Comet in Cast on Critical together with it, and VISR read only the first. Gem advice didn't know you own the Comet, so it could tell you to cut it again, and never offered to level or support it. The Check-up showed 0 DPS or another skill. Both now see these skills, and supports that a triggered or totem skill can't use, such as Unleash, aren't offered for them.
- **VISR now knows the jewels in your passive tree.** It only knew how many sockets you had, not what was in them. With an empty socket and a bleeding jewel on a bow build that doesn't bleed, 0 of 8 test answers from What next? said a word about jewels; now 8 of 8 put them first. What next? also gets what each jewel adds in Path of Building, and the Check-up tries every jewel mod in an empty socket and names the two that help you most.
- **Fix: Runeforged armour was called a weak base.** VISR compared bases without their Runic Ward, so a Runeforged Slipstrike Vest (226 evasion, 378 Ward) lost to a plain one with 519 evasion, and in 5 of 8 test answers F3 said to craft on that one instead. Now 0 of 8 do. A base is now called better only if it has no less Ward, and for weapons no less total damage: bases with fire, lightning or chaos damage of their own were judged by their physical part alone.
- **Fix:** VISR told Claude that body armour and shields have no movement penalty. It's 1.5 to 5%, depending on the kind.
- **What next? now notices an outdated flask.** It knew neither what your flasks recover nor that a better one exists: with a level 16 Life Flask on a level 90 character, 0 of 8 test answers mentioned it. Now 8 of 8 suggest the Ultimate Life Flask, a cheap step with 3.5 times the base recovery.
- **F2 and F3 on a flask now compare it with the one you wear.** VISR knew what the new flask recovers but not your own, so for a flask that heals twice as much, only 1 of 12 test answers said UPGRADE and most said your flask's recovery wasn't known. Now 6 of 6 say UPGRADE, with both amounts. Charms get the same: how long each lasts, what it gives and its charges.
- **Fix: F3 on a Normal (white) item had no odds.** VISR told Claude neither which mods it can get nor their chances, so 11 of 12 test answers called the odds unsure, some because "this base has no measured weights". Now 9 of 12 give real odds, and 1 of 12 is unsure. F2 gets the same facts.
- **Fix:** on flasks, charms and items without mods, F2 and F3 listed help text such as "Right click to drink" as lines Path of Building can't calculate.
- **Fix: F3 told you to raise the budget when no budget could help.** For a goal nobody has measured the odds of (critical hit chance on weapons, since 1.0) or one whose place a weaker mod on a Magic item already takes, the panel said "No route fits this budget: raise it". It now says why there is no route, and with a very large budget it no longer calculates for minutes first. VISR also no longer suggests a weapon goal it can't give odds for.
- **Fix:** F3 never offered an Essence of Battle for accuracy on a weapon, and counted a used one as a Regal Orb in what you've spent.
- **VISR now knows what Path of Building can't calculate.** On about half of the uniques at least one line isn't in PoB's numbers, often the one the item is worn for, and VISR trusted the numbers. F2, F3 and What next? now name those lines on the item you check and on the one it would replace. With Drillneck (arrows return after piercing) worn, a strong rare quiver was called an UPGRADE in 8 of 8 test answers; now it's a SIDEGRADE that says what you'd lose, in 8 of 8. A clear upgrade over a weak unique (a rare ring over Perandus Seal) stayed one in 8 of 8.
- **Build notes for Worldcutter Knights and Masters at Arms** (new game data, no update needed), and a line for Cyclone. These builds carry Greentusk, a level 10 sword, for its Parried effect, which Path of Building can't calculate: in 7 of 8 test answers VISR said to replace it with a strong rare sword. With the notes, 0 of 8.
- **Fix:** F2 and F3 listed a totem, warcry or mark skill without that tag, so an answer could call "+1 to Level of all Totem Skill Gems" unsure for a totem such as Dark Effigy (1 of 6 test answers did).
- **Build notes for the Herald of Ice Ritualist with Fellflight** (new game data, no update needed). Its amulet is what lets Pounce be used with the mace, and VISR didn't know: in 8 of 8 test answers it called a rare amulet an upgrade over it.
- **F2 and F3 now tell Claude your skills and supports**, with each skill's tags. It was meant to and didn't, so an answer could not tell whether "+ to Level of all Melee Skills" does anything for you, or said it was unsure what you use. On a spear user offered a melee amulet instead of a projectile one, 10 of 10 test answers asked to check the skill's tags before; 10 of 10 now say to keep the projectile one.
- **Fix: on Linux VISR could stay on top of your inventory.** The first time it should have moved aside with the game in front, it didn't. Seen with no window manager, openbox and xfwm4 (XFCE).
- **VISR goes to the monitor the game is on.** With two monitors it used to stay on the main one, and on Linux at the far right of both together, whichever one you played on.
- **Fix: on Linux you couldn't type in the follow-up box.** The keyboard stayed with the game: what you typed went there, and the question was never sent. Now VISR has the keyboard while you type, and the game gets it back on Enter, Esc or a click on the game.
- **Fix:** the Enter that sent a follow-up (or the Esc that left the box) was taken for the game's own, so VISR could stop moving beside your inventory until the next F2 or Esc.
- **Fix:** on Windows, a mistyped key combination in `config.json` (such as `ctrl+shfit+d`) stopped VISR from starting. It now starts, and the start screen names the hotkey.
- **Path of Building's engine starts faster and takes less memory:** it no longer builds PoB's lists of uniques and rare templates, which only PoB's own item window shows. In our tests on Linux it started in 2.1 seconds instead of 3.8 and took about 55 MB less at the start, with the same numbers from PoB.
- **Go back without a tray icon:** **Check for updates** now has **Go back to the previous version** under its answer. Until now only the tray menu had it, which some desktops (GNOME) don't show.
- **Fix:** with market prices on but never downloaded, F3 left out goals, odds and costs without a word. It now says that the prices couldn't be downloaded.
- **Fix:** an update download that failed wrote "Update not installed" over the answer or page you had gone to in the meantime. It now only says so in the status line there, and the start screen still offers the update.
- **Fix: a typo in `config.json` could stop VISR or its F2.** A `copy_keys` that isn't a key combination (`ctrl+alt+cc`) made F2 and F3 do nothing, and a `window.width` below zero stopped VISR from starting. Both now keep their default, and the start screen names the setting.
- **Fix:** on Linux, a hotkey written `control+...` never fired.

## 1.12.1 (2026-12-27)
- **History shows what you asked:** follow-up answers were listed with a **?**, and now show your question.
- **Fix:** a corrupted unique was given the uncorrupted one's market price without a word. The price list has no corrupted ones, and the answer is now told so.
- **Fix:** new game data failed with "couldn't get the game data from GitHub", again on every **Try again**, when a VISR build had come out since VISR found it. It now gets the current file.

## 1.12.0 (2026-12-27)
- **What a gem is worth:** with market prices on, F2 on a cut gem now comes with an estimate, and follow-ups like "how much is it worth" can answer. A skill, spirit or support gem is worth about its uncut gem of the same level, because the Hooded One can turn it back into one. For added sockets and quality you see what they cost to make. Level and quality that your gear adds don't count. Kalguuran skills, such as Rain of Blades, can't be made from an uncut gem and are priced as what they are: a few Exalted Orbs. If prices are off, a question about worth tells you where to turn them on.
- **Fix: gem advice suggested gems you had no Spirit for.** It saw only your total Spirit, not how much was still free, and not what a gem reserves. Both now go with the question, so with too little free it says so: level a gem you have, make room by switching something off, or save the uncut gem. Item checks and What next? see the free Spirit too.
- **Fix:** the Check-up and What next? didn't know what each skill reserves, so when you were short of Spirit they could suggest switching off one that doesn't free enough. They now see the figures.
- **Fix:** gem advice offered **Herald of Ash**, the **banners**, **Convalescence**, **Seething Metal**, **Trail of Caltrops** and **Spirits of Solerai** for an Uncut Skill Gem. They're cut from an Uncut Spirit Gem, and are now offered and levelled there.
- **Fix:** gem advice read a gem's level with the bonuses from your gear. It now goes by the gem's own level.
- **Fix:** with market prices on, the start screen kept saying they weren't downloaded yet, or how old the last ones were, after new ones had arrived.
- **Fix:** F2 on currency said **No market price found** when the price list itself hadn't been downloaded. It now says that.

## 1.11.0 (2026-12-27)
- **Faster item checks:** F2 on an item answers about a third sooner, some clear downgrades in half the time. The facts and Path of Building numbers are already worked out, so Claude thinks less before it answers. In our tests the verdicts held up, but the lines under them now and then leave out a detail. Set `check_effort` to `"medium"` in config.json to get the longer thinking back. Follow-up questions, crafting and gem advice think as long as before.
- **Build notes for the Gas Arrow Infiltrator**, so item checks and What next? know that The Flame of Hope is the build and what it asks of the rest of the gear. Versions from 1.5.0 on get them as new game data too.
- **Fix: a save Path of Building can't open showed another build's numbers.** After VISR had measured one build, a save from a newer PoB2 (or a damaged one) got that build's figures on item checks and the Check-up, as if they were its own. Such a save could also stop PoB's numbers for every save until a restart. VISR now says it couldn't open the save.
- **Fix:** gem advice on an Uncut Support Gem left out supports you could cut. Only one support of a family was offered for all your skills together, so it could miss Lightning Mastery next to Fire Mastery, or Multishot for a bow skill. Each skill now gets every choice that fits it.
- **Fix:** gem advice and **Better supports** never offered to trade a support for another of the same family and tier, such as Lightning Mastery for Fire Mastery, or one Inhibitor for another.
- **Fix:** the Check-up showed a skill as **0 DPS** without saying why when what you wear can't use it, such as a bow skill with no bow. It now gives Path of Building's reason, and says so too when your main skill is the one left out and another is shown.
- **Fix:** **Gear** said no Path of Building save was found when your save had nothing equipped.
- **Fix:** Setup said a file or folder wasn't found when its path was pasted with quotes around it, as Windows' **Copy as path** gives it.
- **Fix:** F3 on a unique said "VISR doesn't know this item's mods". It now says that a unique's mods are fixed.
- **Fix:** a price of one orb read "1 Exalted Orbs".

## 1.10.0 (2026-12-26)
- **Price trends:** with market prices on, F2 on currency and uniques also says how the price moved this week. Prices that are only rough, because few are for sale or they jump around, are marked.
- **What your stack is worth:** F2 on a stack of currency shows the value of the whole stack.
- **F2 on a Waystone says whether to run it:** RUN IT, RISKY or SKIP IT, with the mods that hurt your build. It was judged as gear before, with answers such as DOWNGRADE. F3 does the same: it gave a gear crafting plan, often telling you to sell the map.
- **Build notes for the quarterstaff Martial Artist** (Whirling Assault, Falling Thunder), so item checks and What next? know what this build wants from gear. Versions from 1.5.0 on get them as new game data too.
- **Fix: Runeforged and Runemastered uniques have their own price.** They were shown at the plain version's price, which can be many times too low. One that nobody has listed shows no price instead of the plain one's.
- **Fix: crafting routes only name what you can use.** A route could tell you to use a corrupted essence (Essence of Hysteria and the like) on a Magic item, which the game only allows on Rares. It could also end in orbs or omens that no try would ever reach, such as Exalted Orbs after an essence that already finishes the item.
- **Fix:** crafting suggested maximum Life for a **Chaos Inoculation** character, who gets nothing from it.

## 1.9.0 (2026-12-26)
- **F2 on currency answers at once.** Currency, omens, runes, Tablets and Relics were judged like gear, with verdicts such as SIDEGRADE for an Exalted Orb. VISR now shows their market value (if prices are on) without asking Claude.
- **Unidentified items answer at once.** Their mods are hidden, so VISR now says to identify them instead of asking Claude, which could only guess a verdict.
- **F2 on fragments and keys answers at once too.** Map fragments, pinnacle keys, Djinn Baryas, Ultimatums and Logbooks were judged like gear ("CAN'T USE"). They now show their market value (if prices are on) without asking Claude.
- **Fix: gem advice sees all your options.** Claude was only told about 30 of the skills an uncut gem can make (often leaving out attacks for your own weapon), 25 spirit gems and 60 supports, and is told to recommend nothing else.
- **Fix: jewel advice sees every mod.** For jewels, only 24 of the up to 80 mods that can still roll reached Claude, picked alphabetically. Long lists of desecrated mods are sent whole too.
- **Fix: items you can't use yet were not recognised.** For an item above your level or attributes, the game writes "You cannot use this item" above its name, and VISR read that as the name: no item facts, roll odds, Path of Building numbers for uniques, price or gem advice.
- **Gem advice reads each support in full.** Half of the support descriptions reached Claude cut off mid-sentence, often losing the drawback at the end.
- **Fix: crafting knows about your desecrated mod.** On an item that already had one, VISR still listed the desecrated mods it could get, as if you could use a bone again. A mod you haven't revealed yet is now named as that, with what it can turn out to be.
- **Fix:** crafting on an **Exceptional** base lost track of the item after the first orb, so the next F3 started over.
- **Fix:** a Magic **Crown Mace** whose first mod is "Heavy" (more physical damage) was read as a **Heavy Crown** helmet, so its advice was about the wrong item.
- **Fix:** an answer that named the skill gem **Corrupting Cry** got the red **Can't be undone** warning about corrupting an item.
- **Fix:** if you saved another build in Path of Building before asking a follow-up, VISR told Claude that the differences were steps you had done.
- **Fix:** with market prices on, anything worth a small part of a Divine Orb (most uniques and currency) showed as "about 0 Divine Orbs", to Claude too. It's now said in Exalted Orbs.
- **Fix:** if you never wrote a build profile, every check sent Claude the empty template, with its `<name>` and `<class>` blanks, as if it described your build.
- **Crafting odds on item checks:** the instructions told Claude there are no measured odds while VISR sent them. They now say to use them.
- **Back to your last answer:** open it from **History** and it has its **I equipped this** and **Flag** links and the follow-up box again, so looking at **Gear** no longer costs you a second check. A follow-up that failed isn't shown above it as if it had been answered.
- **F3 asks Claude a little sooner:** crafting routes are worked out 15 to 25% faster, and looking up the base of a Magic or Normal item is now instant. On a slow PC the **IF IT LANDS** line is no longer dropped when Path of Building answered a moment late.
- **A shorter window:** pages without a verdict, such as the start screen, **Gear** and **History**, no longer leave an empty band above their text.
- **Fix:** on **Better supports**, some supports showed no description.

## 1.8.0 (2026-12-25)
- **A warning before anything permanent.** When an answer tells you to corrupt an item or use a socket-bound rune, VISR adds **Can't be undone** at the top, whatever Claude wrote.
- **Socket-bound runes count as a socket that's gone.** Kolr's Hunt, the Legacy runes and others (90 in all) can never be replaced. VISR now knows which they are, on the item you check and on your gear, and offers no rune for that socket.
- **Nine skill gems at most.** VISR counts the slots you use, without the skills your weapon, tree or gear gives. With all nine taken, advice to add a skill names the gem that comes out.
- **Items count with their real quality.** Path of Building fills in 20% quality, so items without it looked better than they are. Now they count as they are, and a second line says what 20% quality would add.
- **Numbers that depend on a Path of Building setting** come with the setting and both values, for example your effective hit pool with 0 and with 3 Wind Dancer stages (check-up and **What next?**).
- **The check-up names wasted Withered passives,** such as Blighted Blade, on a build without damage over time or the keystone Withering Disintegration.
- **Follow-ups notice a new save.** Steps you've done since the first answer aren't advised again. **Ask Claude which first** measures again when your save changed.
- **Claude is told to be more careful:** unconfirmed things go on an "unsure" line and never in the steps, 0% in Path of Building doesn't mean useless, and rare drops are luck, not a plan.
- **Fix:** under a weapon check, **Equipped in Weapon 1** was offered three times. Now there's one link per weapon set you have (**Weapon 1** and **Weapon 1 Swap**).
- **Fix:** item checks could suggest a resistance rune for a weapon. Runes give resistance only in armour; in a weapon they add damage.
- **Less to read.** The start screen now says which PoB save and resistance penalty VISR uses, where you are and anything that needs fixing, without the fixed tips and the list of everything you wear (that's the **Gear** button). History shows the day of older answers, and the check-up no longer names the same supports twice.
- **Linux: the program is about 4 MB smaller to download** (a fifth): it no longer carries picture formats it never opens.
- **Fix:** a setting with the wrong kind of value in `config.json` (a word where a number belongs, say) no longer stops VISR from starting. It uses the default for that setting and names it on the start screen.
- **Works with Path of Building 0.28** (December 24), which has patch 1.0.1: new and Runeforged bases, the support Break Posture, corrected requirements and skill tags. It arrives as new game data, without a new version.
- **Fix:** the passive Instruments of Power lets a Focus stay next to a staff for spells, not next to a quarterstaff.
- **Linux: Path of Building's engine starts about 2 seconds sooner,** so the first F2 and F3 back in the game wait less for it.

## 1.7.0 (2026-12-24)
- **Try before you spend.** The crafting panel (F3) has a new line, **IF IT LANDS**: what the finished item would change for your character compared with what you wear now, by Path of Building, before you use any currency. It changes with your goals, and says so when the item wouldn't be better.
- **F2 and F3 right after a break wait for Path of Building.** VISR stops PoB's engine when you've been away for a while, and the first answer back in the game went out without PoB's numbers. Now it waits the few seconds the engine needs to start.
- **Check-up opens at once when nothing changed.** It measures again when your save, the gear you marked, your area or your deaths changed, or when you click **Check again**.
- **From What next? back to the check-up** in one click.
- **Check for updates on the start screen,** for desktops without a tray icon. When an update is waiting, the same spot says **Restart to install the update**.
- **Build note for dagger Acolytes of Chayula** (Blade of Night, Shadow Assault, Eclipse), already out as new game data: flat elemental damage and Melee Skill levels on the daggers before increased physical damage.

## 1.6.1 (2026-12-23)
- **Better supports for all your skills.** A new link on the Check-up page looks for the best other support for each of your damage skills, the basic attack included, and shows what it gains, what it does and what you'd give up. It runs only when you click it.
- **The same support can go on several skills.** VISR still followed the old rule of one copy per character, which GGG removed in 0.3.0, so gem advice and the check-up left out supports you already use elsewhere. It also knows the few supports that belong to two families, such as Expanse.
- **The start screen shows which version you're running,** in its top right corner. Until now only the tray icon and the Updates page did.

## 1.5.0 (2026-12-23)
- **Ready for patch 1.0.1 (December 23).** Rings' elemental and chaos damage and amulets' spell damage have the new, higher ranges, and the crafting odds count how much more or less often GGG made ring and amulet mods roll. Eight build notes say what the patch changed for them: Cyclone, Squire, slam Titans, poison bows, traps, lightning crossbows, minion Infernalists and Stormweavers.
- **New game data without a new VISR version.** After a patch, **Updates > Check for updates now** can offer newer item, gem and passive data, game notes and build notes: about 0.3 MB, downloaded when you click, used from your next check on, no restart. The daily check, off by default, mentions them too.
- **What the daily check finds is one click away.** The start screen shows the link by itself, and without a tray icon VISR no longer sends you to one.
- **The Linux program comes with fresh game data.** It used the data last saved in the repository, sometimes a few days behind the Windows one. Both now fetch it for every build.
- **The update page links to the full release notes.** Long notes are cut there, and **Full notes** opens the rest in your browser. While it restarts, the version from source no longer says it's already the new one.
- **Gem advice warns before you reshape a gem with extra sockets.** Reshaping at the Hooded One takes a skill gem back to 2 support sockets, so the Jeweller's Orbs spent on it are lost. VISR only said that a cut isn't permanent. Checked against GGG's 1.0.0c notes.

## 1.4.0 (2026-12-23)
- **Cheaper crafting routes with the Omen of Greater Exaltation.** One Greater Exalted Orb plus this omen adds two mods and currently costs less than two orbs. VISR now plays these routes too, shows them when they're worth it, and counts their cost right when you press F3 after the step.
- **Crafting plans follow the order most players use.** Essence or Regal, when a bone comes last, and which omens save money: checked against the wiki's crafting guide, today's prices and the game data.
- **Fix: two wrong facts in VISR's game notes.** Poison lasts 4 seconds, not 3, and the new Withered keystone is called Withering Disintegration. VISR also knows the new numbers for ignite, bleeding and Exposure now. All of it is checked against GGG's own patch notes.
- **Build notes for two more builds.** Knights with a Squire and Spirit Walkers with companions now get gear advice made for them. The notes for Eviscerate and slam Titans are up to date with December 20.

## 1.3.0 (2026-12-23)
- **About 70 MB of memory instead of 250 while you're not playing.** Path of Building's engine now starts when the game comes to the front and stops half an hour after you leave it. The Check-up page starts it by itself, so it works without the game too; it then takes about 10 seconds longer.
- **One button fewer.** **Next** is now **Compare with your build guide** on the Check-up page, so everything about "what should I improve?" is in one place. It works right away, also while the check-up is still measuring, and the window is a bit narrower again.
- **Checks use about 5% less of your Claude limit.** Claude now gets your notable passives by name and one total for everything your tree gives, instead of the full text of each notable. In a side-by-side test the verdicts stayed the same.

## 1.2.0 (2026-12-23)
- **New: Check-up, why you die and what helps most.** Click **Check-up** in the title bar. VISR measures your saved character with Path of Building's own engine and shows the biggest hit you survive for each damage type next to what an enemy, a boss and an endgame boss hit for (Path of Building's estimates), what causes it, and what holds your damage back, down to what each support gem really adds. Then it tries real changes (a mod on each item, a better support, passives within 5 points) and lists the five that help most, with the measured gain and a rough cost. Claude is only asked when you click **Ask Claude which first**.
- **Check-up after a death.** Click the damage type the game's Death Recap shows, and VISR looks for fixes against that hit only. The check-up also counts your deaths per area from the game's log.
- **Fix: VISR knows area names again.** Path of Exile 2 1.0 writes them differently in its log, so VISR showed a code such as `G3_2` instead of the name, and noticed a quest reward missing from Path of Building one act late.
- **Fix: no more "check your internet connection" for other errors.** When Claude Code stopped because a file was missing, VISR blamed your connection.
- **You can see when a page goes on.** VISR now says "more below" at the bottom right; scroll, or click it. On the update screen the install button could be out of sight without a hint.
- **VISR uses a third less memory.** With Path of Building's engine running it needs about 250 MB instead of 380, and after a check-up about 340 instead of 480 (measured on Windows). The engine takes about a second longer to get ready in the background; checks are as fast as before.

## 1.1.0 (2026-12-23)
- **New crafting screen with goals, a budget and routes.** Press F3 with market prices on. VISR suggests what to aim for on this item, plays every sensible route thousands of times with the measured odds and today's prices, and shows up to three with their chance, average cost and worst case. Claude recommends one and says why it fits your character. Click a goal to change the mod or its lowest roll, and click the budget to change it; VISR remembers it. Until now Claude estimated the total on its own.
- **F3 after each step shows what's left.** VISR works out from the item what the step cost, and shows the budget left and whether the chance went up or down. If the cost is off, click it and type the right one.
- **Weapon goals come from your own build.** Path of Building works out which mods add most damage to your character, and VISR suggests those. Without Path of Building it goes by your skills' damage type.
- **More weapons have crafting odds.** Bows and most crossbows had no percentages for suffixes, because one new tier of a mod was enough to leave the whole mod out. VISR now uses the tiers that were measured and marks the mod with `*`.
- **F2 and F3 work right after Flag this answer.** On Windows the keyboard stayed with VISR after you typed a note, so the keys did nothing until you clicked the game.
- **Greater and Perfect orbs are described correctly.** VISR said they might have nothing to roll on a low item level base. They can always roll something, but it's mostly a waste there.
- **Crafting odds say how far to trust them.** The odds were measured on patch 0.4. VISR now compares every measured mod with today's game data and marks the ones that changed since, so a plan can say when its odds are less sure.
- **Crafting plans leave out omens nobody sells.** VISR could plan with the Homogenising, Coronation, Alchemy and Greater Annulment omens, which have no seller this league. It now uses an omen only if it has a current price or you hold one.

## 1.0.5 (2026-12-23)
- **Setup no longer covers your browser.** It stayed on top of every program, so it was in the way while you copied a guide link, and **Open profile** opened behind it. It still stays above the game, and the **Setup** button brings it back.
- **Setup always has the keyboard when it opens.** After F2, the click on **Setup** could end up on the game, and you had to click into Setup before you could type.
- **F2 works right after you use the tray menu.** On Windows the keyboard stayed with VISR's hidden tray window, so F2 did nothing until you clicked the game. It now goes back to the window you came from.
- **Updating tells you VISR comes back by itself.** VISR used to vanish for about 10 seconds while it swapped in the new version, which looked like a crash.
- **Uncut gems suggest only skills your shield and weapon pair can use.** With a buckler, VISR still offered skills that need an armoured shield, such as Shield Wall, and with one dagger it offered Duplicity, which needs two daggers or a dagger and a buckler.
- **Jewel plans know what liquid emotions cost.** With market prices on, a crafting answer for a jewel sees the current price of every emotion that works on it, so it can put the cheap ones first.
- **Market prices update about every hour.** GitHub skipped most of the scheduled updates, so prices were often 4 to 8 hours old. Each update now starts the next one. You don't need a new VISR version for this.

## 1.0.4 (2026-12-23)
- **VISR knows what popular 1.0 builds want from their gear.** When your Path of Building save matches one of about 20 builds (for example Eviscerate Master at Arms, Ice Shot Deadeye, trap Infiltrator or minion Infernalist), item checks, crafting plans and **What next?** use what players of that build reported: which stats come first, which uniques hold it together, and what not to swap away. Your own build profile and Path of Building's numbers still come first. If your build isn't covered, nothing changes.
- **Your equipped gear is read correctly from Path of Building 2 0.27.** That version saves an imported item's mods as roll ranges, such as `(60-79) to maximum Life`, and VISR passed them to Claude like that, with no tiers. Claude now gets the values you really have (`+68 to maximum Life`), and **What next?** shows the tier of every mod again.
- **F2 works right after you close Setup.** The keyboard stayed with VISR's own window, so F2 did nothing until you clicked the game. It now goes back to the window you came from. If you press F2 while you're in Setup or the follow-up box, VISR tells you to click the game first.
- **VISR says what's wrong when Claude can't answer.** Without internet it showed only a counter for 90 seconds, then blamed its own time limit. It now says so while Claude keeps trying, and tells apart no connection, not signed in, a plan limit, Claude being busy and a missing Claude Code, each with what to do. **Try again** repeats the same question.
- **An answer never lands under another item's name.** Opening History, Gear or the update page while Claude was working could put the new verdict under the old item. The page you opened now stays until the answer is there, and the answer brings its own title back. Clicking the **V I S R** title returns to the running check.
- **Half an answer no longer looks finished.** When Claude was cut off partway, the first part was shown and kept in History like a normal answer. It's now marked **ANSWER CUT OFF** and not kept.
- **Small grey text is easier to read.** Menu items, hints and the footer were a dark grey on a near-black background; they're now lighter.
- **The passive tree shows your class's own nodes.** Some nodes are different for a Shadow, Witch, Huntress, Druid, Duelist or Abyssal Lich, and VISR told Claude about the wrong ones: a Shadow's *Assassinate* was read as *Crashing Wave*.
- **Weapon-set passives are no longer added together.** Only one weapon set is active at a time, but VISR summed both, so two 10% passives in each set looked like 40%. Claude now gets the shared total plus what each set adds, also for the third set of a Master at Arms.
- **Items whose base shares its name with another are read correctly.** Level 54 Studded Boots were described as the level 28 ones, with 102 evasion where they have 186, and every Two-Stone Ring as Fire and Cold. VISR now tells them apart the way Path of Building does. The stronger one also shows up as a better base for the weaker one.
- **New skills from an uncut gem are ones your weapon can use.** VISR went by words in the weapon's text: a Bombard Crossbow got bow skills, a dagger called Glass Shank got skills for any weapon, and a caster staff got quarterstaff skills. It now uses the weapon's real type, also for persistent buffs such as Heralds.
- **Skills that share a name with one from a unique item are kept apart.** Spark, Ember Fusillade, Lightning Bolt and Decompose were mixed with the versions some uniques trigger, so VISR left out supports that fit your own gem. It also calls Skeletal Sniper a gem you can cut, and reads Supporting Fire as a skill; before, it took it for a support.
- **Open mod slots are counted right on bases that change them.** A Dusk Ring says `+1 Prefix Modifier allowed` and `-1 Suffix Modifier allowed`, but VISR counted three of each as on any Rare. It now follows such lines on rings, amulets and runes, and knows that a Rare jewel holds two of each.
- **Mods with two lines get their real tier.** On equipped gear, a mod such as `77% increased Physical Damage` with `+192 to Accuracy Rating` was rated as two weak mods. It's now recognised as one mod, here the best tier. Fractured and desecrated mods on equipped gear get a tier too.
- **Jewel crafting with liquid emotions.** Press F3 on a jewel and Claude now knows the exact mod each emotion adds to it, such as *Concentrated Liquid Fear* for critical damage.
- **Diamonds and Time-Lost jewels are recognised.** VISR had no facts about them, and took a Magic Time-Lost Ruby for a plain Ruby. Claude now gets the mods they can roll, and whether each counts for small or notable passives in the radius.
- **No more crafting advice for finished items.** Items marked `Twice Corrupted`, `Mirrored` or `Sanctified` were treated as if you could still craft them; only `Corrupted` was noticed. Flasks and charms no longer come with the tip to make them Rare, which isn't possible.
- **Crafting odds no longer pretend to know what they don't.** On wands and staves, up to two thirds of the prefixes that can roll have no measured weight, `+ to Level` mods and spell damage among them, so the percentages for the rest were far too high. When more than a quarter of the prefixes or suffixes is unmeasured, VISR now gives Claude the list without percentages. This also applies to the suffixes of bows, crossbows, maces and some other weapons.
- **"Better bases" checks your attributes.** VISR only looked at the level, so it could suggest gloves that need 101 Strength to a character with 7. Bases out of reach are left out, and ones you nearly qualify for say what's missing.
- **"I equipped this" with a two-handed weapon takes your shield off.** VISR kept telling Claude that you still wore it. Passives that change this, such as Giant's Blood, are taken into account.
- **Rune effects are right for foci and quarterstaves.** On a Focus, VISR listed what runes do in a wand or staff. Runes with both a general and a special effect for an item type now show both, and the soul core list is complete; it used to stop after 12, even though a dagger can take more than 30.
- **Crafting plans know more of 1.0.** Spell skill levels are now prefixes on wands, staves and foci. Rib bones also work on shields and foci, and Cranium bones on jewels. The rough odds for a single resistance on jewellery were too low.
- **Rings and belts:** mods that only come from the Genesis Tree, such as minion life, are no longer listed as something an orb can add.
- **Advice follows the 1.0 rules** for Withered, Poison, broken armour, critical chance on weapons, and charm slots.
- **Missed-reward warnings name the right places for 1.0.** The +40 Spirit and 5% life rewards moved from the old interludes to Act 5 (Blighted Crypt and The Cisterns), but VISR still sent you to Kriar Village and Khari Crossing. The warning now also comes as soon as you've been to those two areas.
- **Unstable Ground is only suggested for Slams.** The game data VISR ships was incomplete for this support, so it was offered for every skill. The same gap hid what Sulphite Grenade, Blazing Vortex, Werewolf Pack and Abyssal Pact are, so few supports were suggested for them.
- **A crafting session keeps going when you start it on a Magic or Superior item.** The Regal Orb, or the first Transmutation on a Superior item, used to begin a new session. VISR is also better at noticing that you've moved on to a different item with the same base.
- **Stopping a check really stops Claude.** When Claude Code was installed through npm, a cancelled or timed-out check kept running in the background and using your plan.
- **One error no longer stops the hotkeys.** An unexpected error, for example a settings file that couldn't be saved, could leave VISR open but deaf to every key until a restart.
- **The verdict shows even when Claude writes a sentence before it.** The window used to keep saying *Consulting Claude* over a finished answer.
- **Auto-hide counts from the answer.** With a short auto-hide time, the window could disappear while you were still waiting.
- **Closing Setup keeps the answer you were reading.**
- **A mistake in `config.json` no longer costs you your settings.** One wrong comma, or a file saved by some editors, and VISR replaced it with the defaults without a word. It now keeps yours as `config.broken.json`, and the start screen says so, with the line of the mistake. A crash or power cut while VISR saves can't damage its files anymore either.
- **Build notes saved by any editor work.** With an é or a – in a `character.md` saved as "ANSI" or "Unicode", checks hung on *Consulting Claude* or VISR didn't start. If a check can't be prepared for another reason, VISR now says so instead of waiting forever.
- **The whole window stays on the screen.** On a low screen, the follow-up box or a long answer could push its lower part out of reach. It now moves up, and answers that are too long scroll.
- **Char opens your build notes on a fresh Windows.** Without a program for `.md` files, Windows asked which app to use. VISR now uses Notepad then.
- **Setup is easier to use on a small screen.** The mouse wheel no longer gets stuck over the notes box, messages under **5. Your build** aren't cut off, a new profile shows from its start, and Setup opens in the same place every time, next to VISR's window.
- **Setup can check your login and create your profile at the same time.** Pressing **Create build profile** during a check did nothing and left the button off.
- **Setup says why Claude didn't answer**, for example that you've reached your plan's limit. It said *no answer*, or told you to sign in.
- **Setup asks before closing stops Claude** while it's still writing your build profile. It used to throw the profile away.
- **Setup says when your settings or profile couldn't be saved**, for example because the disk is full.
- **A folder VISR can't save files in gives a clear message.** Before, VISR just didn't start.
- **A damaged `VISR-new.zip` no longer stops VISR from starting.**
- **Another character's level no longer counts as yours** when Path of Building knows which character your build is from.
- **The level notice only mentions the patched PoB2 if you have it.** Everyone else is told to re-import.
- **Show / hide in the tray** works on the first click after another program was in front.
- **Linux:** key combinations such as `ctrl+f2` work while you hold another key, for example to walk, and no longer fire again and again while held. The normal F2, F3 and F4 were never affected.
- **Long release notes** in the update window end after a whole entry and say how many more changes there are.

## 1.0.3 (2026-12-23)
- **Live market prices with one tick.** Tick **Use live market prices** in Setup (off by default), and VISR knows what uniques, currency and crafting materials sell for. Prices update on their own while you play, without a new VISR version. The start screen shows how old they are, and Claude is told when they're too old to trust. Your own `prices_url` keeps working, and now refreshes while you play too.
- **Windows:** clicking VISR's window no longer takes the keyboard away from the game, and the window stays out of Alt+Tab. VISR always meant to do this, but its see-through effect switched it off. Typing a follow-up question still works. Opening VISR while you play, for example after an update, leaves the keyboard with the game too.
- **Check again on the start screen.** After you fix something in Path of Building, click it and the notices that no longer apply go away. A new save is also noticed by itself within about 30 seconds, and clicking the **V I S R** title brings the start screen back.
- **Setup fits on low screens.** On a screen under about 950 pixels high, its lower part and the **Save and close** button could end up out of reach. The boxes now scroll and the button is always visible.
- **Setup makes it clear where to paste your build.** The paste box has a label and an outline, and the second box, which only shows Claude's finished profile, stays hidden until there is one.
- **Setup shows what Path of Building is really doing.** Its row changes from *Starting* to *Ready* by itself. If you install Path of Building while VISR is running, **Save and close** now starts using it; before, you had to restart VISR.
- **The old-save notice no longer claims hours played.** "You've played about 20 h" was really the clock time since your save, breaks included. It now says how old the save is.
- **`visr.log` no longer shows your user name.** Your own folder is written as `~` in file paths, so the log is safer to send when you ask for help.
- **The first start from source shows what it's doing.** A small window says that VISR is installing its packages, where before nothing happened for up to a minute. Starting VISR again in the meantime waits for that install; it used to run a second one at the same time.
- **Linux:** `start.sh` repairs its private Python environment when setting it up was cut off, or when a system upgrade replaced Python. Before, you had to delete `.venv` yourself.
- **The window really opens fully on screen.** On Windows its right edge was still cut off for about half a second at every start, and wide letters in the line at the bottom could push the ✕ button off the screen.
- **Linux:** on a desktop without a system tray, `visr.log` has one plain line about it instead of two long error reports at every start.

## 1.0.2 (2026-12-22)
- **The first start from source works on a clean computer.**
  - **Windows:** on a newly installed Python, the first start stopped with `The 'keyboard' package is missing`, and only the second one worked.
  - **Linux:** a C compiler is no longer needed. One of the packages pip added by itself had to be compiled, though VISR never uses it.
  - **Linux:** `start.sh` lists everything that's missing at once, and starting without a display gives a clear message.
- **Running from source on Linux works again.** In the 1.0.0 and 1.0.1 downloads, `./start.sh` stopped with `env: 'bash\r': No such file or directory`, because the zip was packed with Windows line endings. Download `VISR-src.zip` again if you hit this. Windows wasn't affected.
- **The window opens fully on screen.** With some fonts and display sizes its right edge, with the ✕ button, could start partly outside the screen.
- **Crafting advice uses the new names from game patch 1.0.0c.** The upgrading Forgemarks are now called Sanguar Resin, Sanguar Thread and Sanguar Oil (they were Crimson Copper, Crimson Leather and Crimson Silver). VISR suggested the old names, which you can no longer find in the game. Prices work under either name.

## 1.0.1 (2026-12-22)
- **The Linux program starts again on Ubuntu 24.04 and other systems with glibc 2.38 to 2.41.** The 1.0.0 one stopped with a `GLIBC_2.42 not found` error. If you have it, download `VISR` once more by hand, because it can't start to update itself. Windows and running from source weren't affected.
- **Quest rewards work with Path of Building 2 0.27.** PoB2 moved them from Configuration to nodes on the passive tree, so VISR would have warned about rewards you already had. It now reads them from the tree, and still understands older saves. If a save has no quest rewards at all, you get one line instead of one per reward.
- **Patched PoB2:** keeps the quest rewards you allocated on the tree through imports, and a new act's estimated resistance penalty no longer gets stuck on the first estimate. Copy the new patch file if you use it; `pob2-patch/README.md` has the steps.
- **Newer game data** from PoB2 (20 December). Builds had been keeping the 14 December data because of the same change.

## 1.0.0 (2026-12-22)
**The first release of VISR.** Hover an item in Path of Exile 2, press F2, and Claude tells you whether it's an upgrade for your character, using Path of Building 2's own numbers. It also plans crafts (F3), picks gems and tells you what to upgrade next. It runs on Windows and Linux.

New since the last build:
- **VISR can update itself, when you ask it to.** The tray menu has a new **Updates** entry: **Check for updates now** shows what's new, and **Download and install** gets the update and restarts VISR. **Go back to the previous version** undoes it. It works the same on Windows and Linux.
- **Optional daily check, off by default.** Turn on **Check once a day** in Setup or the tray menu to hear about new versions. Nothing is downloaded or installed without a click, and you can skip a version.
- **Every download is checked first.** VISR only accepts releases from its own GitHub repository that GitHub has locked against changes, and compares the file's size and SHA-256 checksum (from source, also the version inside). If anything is off, the download is deleted and nothing changes.
- **Version numbers:** release builds show their version in the tray tooltip and the HUD.
- Updating with a file you add yourself (`VISR-new.zip`, `VISR-new.exe` or `VISR-new`) still works.

## 2026-12-20
- **Security: keys and tokens are blanked before anything is written to `visr.log` or shown as an error.** VISR never handles your Claude login, but it records what Claude Code says when a check fails, and `visr.log` is the file you send when asking for help. Anything shaped like an API key, a login token, a GitHub token or a password now appears as `[redacted]`, in log lines, error tracebacks, the HUD and Setup.

## 2026-12-19
- **Security: chat can no longer pose as the game's own log lines.** VISR reads your area and level from the game's `Client.txt`, which also records chat. A message from another player that quoted a line like "You have entered …" or "… is now level 100" was taken for the real thing: it could change the area, act and level VISR works from and put the sender's words into what Claude is told. Only lines the game itself wrote count now.
- **Security hardening before going public:** the build and test jobs only get to read the repository (the publish job alone can write), no job leaves its token on disk, actions are pinned by commit, and the price feed's address is no longer printed in the workflow log. The price feed is fetched over `https` only and refused when it's oversized or not a price table; text from it stays on one line in Claude's input.
- **Linux packages:** `pynput` 1.8.2, and Pillow 12.3.0 or newer.
- **Fix:** "Start with Windows" didn't start VISR when it runs from source (the whole command was quoted as if it were one program name). Turn it off and on again once to rewrite the entry.
- **Fix (PoB2 patch script):** after `Use-Patched-PoB2.ps1`, PoB2 opened a blank build named "Download information not found" on every start, because the shortcut still passed the old install's `Launch.lua`. The script now removes that argument; run it again to repair a shortcut it already changed.
- **VISR has its own repository,** `GTExcelsior/VISR`, with fresh history; builds, releases and the price feed run there on GitHub-hosted runners.
- **Fix:** PoB's own numbers stopped working on Linux with today's PoB2 (stock LuaJIT can't read PoB's new `const` declarations or `a?.:method()` calls). VISR now translates both; PoB2's own LuaJIT on Windows was never affected. When PoB fails to start, Setup and the log now show PoB's whole error, not just "Error:".
- **Documentation brought up to date:** measured crafting odds (and borrowed ones for 1.0 weapon types), mod names as shown in game, price-ordered crafting steps, the Reforging Bench copy limit, keeping the PoB save current, and how the mod weights are built.
- **The optional PoB2 patch is now in this repo** (`pob2-patch/`): the Refresh Everything button, configuration kept through imports, automatic refresh when VISR asks, and a Windows script to make the patched copy your only PoB2 (with `-Undo`).

## 2026-12-18
- **Real odds for crafting:** item checks and craft plans now give the chance of each mod group (and its best two tiers) for one Exalt, Augmentation, Regal or Chaos add, split by prefix and suffix for side-forcing omens. They use the weights Krakenbul and the Prohibited Library measured with recombinators (patch 0.4 for now; each build re-fetches the sheet). Claude adds up the useful groups, gives expected tries and cost, and says when to stop or sell. Weapon types new in 1.0 (daggers, claws, swords, axes, flails) borrow the average of one-hand mace and spear weights (two-hand mace and quarterstaff for two-handers), marked BORROWED; their own mods, such as Shade Limit and Maximum Darkness, are listed as unmeasured.
- **PoB's own numbers work with only the patched PoB2:** when no installed PoB2 is found, VISR uses the clone at `~/PathOfBuilding-PoE2` for its calculations.
- **PoB refreshes itself when you level:** when the game log shows the build's own character above your PoB save's level, VISR leaves a request next to the save, and the patched PoB2 (Refresh Everything fork) refreshes and saves that build while it's open. VISR now also matches level-ups to the build's character by PoB's hash of its name, so an alt levelling no longer counts. Off with `"pob_auto_refresh": false`.
- **Mods are named the way you see them:** VISR no longer passes affix names ("Smouldering", "of the Remora") to Claude, and the rules say to name mods by their text ("the +157 Accuracy mod", "Adds 6-7 Fire Damage"). The game hides affix names on the item and on Varric's bench, so the old answers needed a follow-up question.
- **Crafting order follows the price:** a step that costs more than an Exalted Orb no longer comes before an Exalt the item can still take, unless the cheaper step would make it impossible (an essence or Regal needs a Magic item; a reforge locks the item), and then the answer says why.

## 2026-12-16
- **"No item copied" explains the Reforging Bench:** the game doesn't copy items in its slot, so VISR now says to check the item from your inventory instead.

## 2026-12-15
- **Crafting answers use live prices:** F3 plans, F2's craft-base call and What next? get today's poe.ninja prices (in Exalted Orbs) for the orbs, omens, this item's essences, runes and soul cores, and the Abyss bones and reforging materials for its slot, so "cheapest first" follows the market.
- **Game knowledge (`playbook_rules.md`):** researched 1.0 benchmarks (resistance penalty by act and the campaign rewards, movement speed tiers), crafting routes and common currency-wasting mistakes, and economy notes, with sources. Checks, crafting plans and What next? use it.
- **Fix:** older builds refused this update because it contained a file name they didn't know (`playbook.md`, now `playbook_rules.md`). Updates may now add new code and data files; the player's own files and programs are still refused, and a test keeps bundles installable by older builds.
- **Fix:** the packaged builds were missing `plan_rules.md`, so What next? had no instructions there. A test now checks every rules file ships in every build.
- **Crafting knowledge checked against 1.0:** reforging (Upgrading Forgemarks up to item level 35, Forgemarks up to 64 that reroll marked mods into fractured ones, Bloodvials, one reforge per item), Abyss bone tiers and the Well of Souls, the full omen list and Artificer's Orb sockets.
- **Crafting plans go cheapest first:** cheap orbs and essences come before Exalts and omens, each step says when to stop, and the Artificer's socket and rune come last.
- **What next?** (the **Next** button): your gaps against your build guide, ranked by return on effort, with what to look for. PoB measures what each equipped item adds, and VISR rates every equipped mod's tier against what can drop at your area level.
- **I equipped this:** under every item check, mark the slot you put it in. VISR treats it as worn, including in PoB's recalculated numbers, until your PoB save shows new gear there. It undoes from the Gear view.
- **Flag this answer:** saves a wrong answer, with a short note and everything VISR sent Claude, to `flagged/` for building a test set.
- **The HUD hides while another program is in front** and comes back with the game.
- **Fix:** hotkeys and the inventory key fired in other windows whose title mentions the game (such as a chat about PoE2), moving the HUD as you typed "i". The game window's title must now match exactly.
- **Stale-save nudge:** a warning after 2+ hours of play since your last PoB save, and the welcome screen lists what PoB thinks you're wearing.
- Documentation for a public release: a new README, guides in `docs/`, a security policy, third-party notices and this changelog.

## 2026-12-14
**Runs everywhere**
- **Runs from source on Windows and Linux** (`VISR.pyw` / `./start.sh`). On Windows this works with Smart App Control on: Python is signed, the tray icon is plain Win32 code, and PoB's numbers use the LuaJIT that Path of Building ships.
- First start installs VISR's Python packages, and again whenever an update changes them.
- **Updates from source:** drop `VISR-new.zip` next to VISR and restart, or use the tray's *Restart to install update*. The previous version is kept in `VISR-previous/`.
- **Linux version:**
  - X11/XWayland hotkeys and copy, a tray via pystray, start on login.
  - Finds PoB2 and the game log inside Wine/Proton/Lutris/Bottles prefixes.
  - `start.sh` explains any missing packages.
- **First-run Setup:**
  - Connect your own Claude Code, PoB2 and game log.
  - Paste your build guide links and Claude writes your build profile (`character.md`).
  - Setup shows whether PoB's own numbers are working, and why not.

**Better answers**
- **Path of Building's own calculation engine** in every check: real DPS, life, EHP and resistance changes for the item in each slot it fits. It restarts itself when PoB updates.
- **Item facts from game data:**
  - base stats and better bases you can wear,
  - each mod's tier on this base,
  - what can still roll in open slots,
  - essences, runes and soul cores for the item type,
  - flask, charm and jewel mods, Vaal Orb outcomes and desecrated mods.
- **Passive tree** from your PoB save in every check.
- **Craft potential:** F2 can answer CRAFT BASE with odds, plus a one-click *Plan the craft (F3)*.
- **Gem advice** knows skills that PoB failed to import, never suggests re-making a gem you own, and ignores skill names that are really item names (the dagger "Torment Skewer" isn't the Sword skill Skewer).

**HUD and security**
- **HUD:** a *Clear* button that shrinks it to a strip; slightly see-through.
- **Security:** checks run Claude with no tools at all, the build-profile run gets only web reading, and your own Claude Code skills, commands and settings don't affect VISR's runs.
- **Fixes:**
  - "Failed to load Python DLL" after an exe update,
  - a hang when the window was see-through,
  - a missed F2 press.

## 2026-12-13
- **First version:** hover an item, press F2, and Claude says if it's an upgrade for your character, in a PoE2-styled HUD docked beside the inventory.
- Reads your level, stats and gear from your newest **Path of Building 2** save.
- **F3 crafting sessions:** a step-by-step plan, then F3 again after each step: KEEP GOING / EQUIP IT / STOP.
- **Gem advisor** for uncut skill, spirit and support gems, using PoB2 gem data.
- **Act tracking** from the game log, with warnings when PoB's resistance penalty or quest rewards don't match the game.
- **Optional prices** for uniques and currency through your own hourly poe.ninja feed.
- Follow-up questions, a tray icon, answer history, auto-hide and start with Windows.
- **Portable `VISR.exe`** built by GitHub Actions, with self-update.
