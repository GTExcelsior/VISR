# Using VISR

- [Checking an item (F2)](#checking-an-item-f2)
- [Reading an answer](#reading-an-answer)
- [Check-up](#check-up)
- [What next?](#what-next)
- [Crafting (F3)](#crafting-f3)
- [Gems](#gems)
- [Steps that can't be undone](#steps-that-cant-be-undone)
- [Follow-up questions](#follow-up-questions)
- [I equipped this](#i-equipped-this)
- [Flag this answer](#flag-this-answer)
- [The HUD](#the-hud)
- [Keeping PoB in sync](#keeping-pob-in-sync)
- [Prices (optional)](#prices-optional)
- [Tips](#tips)

## Checking an item (F2)

Hover any item in your inventory, stash or a vendor window, then press **F2**. A few seconds later the HUD shows a verdict:

| Verdict | Meaning |
|---|---|
| **UPGRADE** | Better than what you're wearing in that slot, for your build |
| **SIDEGRADE** | Trades one thing for another; the answer says what |
| **DOWNGRADE** | Worse than what you have |
| **CAN'T USE** | Level, attributes or weapon type don't fit yet |
| **CRAFT BASE** | Not an upgrade as it is, but a good base with open slots that crafting could turn into one. Click **Plan the craft (F3)** under it. |

**F2 or F3 on a Waystone** says whether to run it with your build: **RUN IT**, **RISKY** or **SKIP IT**, with the mods that hurt you (for example lower maximum resistances) and what it pays.

### What VISR gives Claude for each check
- **The item** as the game copies it (advanced copy, with mod tiers).
- **Path of Building's own calculation**: your saved build with this item swapped into each slot it fits (flasks and charms toggled on). For example: Total Life 1,042 → 1,091, Cold Resistance 75 → 68, Full DPS −1.2%. Claude is told to trust these numbers over its own estimates. For a line that only works at times ("during any Flask Effect", "against Shocked Enemies"), it also gets the change while the condition is met, and for one that depends on the distance ("further than 6m") the change at 2 m and at 6 m. Lines PoB can't calculate, such as "Attack Projectiles Return" on Drillneck, are named separately, for this item and the one it would replace, because the numbers leave them out. So is what a jewel does to the passive tree itself (From Nothing, Split Personality, Timeless Jewels). The item counts with the quality it really has. If a weapon or armour has less than 20%, a second line says what raising it would add. For a flask or charm, VISR passes on how much it recovers or how long it lasts, next to the ones you wear, and what the swap does to your damage if your gear uses the flask (The Lethal Draw). When an item changes your maximum Rage, or is what gives you Rage, it also says what the item does at full Rage: Path of Building counts Rage as 0 until you type it in.
- **Item facts** from the game's tables:
  - the base's defences or damage, requirements and implicit, and stronger bases of the same kind you can already wear,
  - each mod's tier on this base ("Tier 7 of 9, 1 = best") and the best this item level could roll,
  - what can still roll in the open prefix and suffix slots (on a Normal item, in all it can get).
  - whether it holds a **socket-bound** rune (Kolr's Hunt, the Legacy runes and others). Such a rune can never be replaced, so VISR counts that socket as gone. The same goes for the gear you wear.
- **Your character** from the PoB save: level, attributes, life and defences, resistances, equipped gear, skills and supports (with each skill's tags, so "+ to Level of all Melee Skills" is judged right), and the passive tree (keystones, notables, ascendancy, what the notables and small passives add up to, attribute nodes, what each weapon set adds, the jewels in it and how many sockets are empty).
- **Your act** from the game log, so resistances are judged with the right penalty.
- **Your build profile** (`character.md`): what your guide says matters.
- **Market value** for uniques, if you turned on [market prices](#prices-optional).

Things you can't wear (currency, omens, runes, soul cores, Tablets, Relics, map fragments, keys, Djinn Baryas, Ultimatums and Logbooks) get no verdict: VISR says so at once, without asking Claude, and shows the market value if prices are on. An unidentified item gets no verdict either: its mods are hidden, so identify it first.

## Reading an answer

Every answer has the same shape, so you can read it at a glance:

```
UPGRADE                                         the verdict
Replaces Ring 1 (Grim Band) and ...             one-line summary
+ Lightning resistance 58 -> 75 (capped)        green: what you gain
- Cold resistance 75 -> 68, under the cap       red: what you lose
~ 1 Exalt: life 12%, cold res 9% (about 1 in 5) blue: odds / what crafting could add
> Put it in Ring 1, then fix cold ...           gold: the one thing to do next
```

**Odds.** GGG doesn't publish mod weights, and the game files don't hold them. VISR uses the weights the community measured with recombinators (Krakenbul's sheet in the [Prohibited Library](https://www.poe2wiki.net/wiki/Prohibited_Library) Discord), so for each open slot it knows the chance of every mod group and of its best two tiers. Claude adds up the groups that would actually help you and gives the expected number of orbs and their cost. Every odds line says which patch the weights are from; they're re-fetched on every VISR build.
- **Borrowed:** weapon types new in 1.0 (daggers, claws, swords, axes, flails) haven't been measured yet, so they borrow the averages of similar weapons (one-hand maces and spears, or two-hand maces and quarterstaves) and are marked as rougher. Their own mods, such as Shade Limit, are listed as unmeasured.
- **Not covered** (jewels, traps): VISR counts groups instead ("3 of 16 suffix groups") and Claude calls the odds rough.

**Mod names.** Answers name mods by their text ("the +157 Accuracy mod", "Adds 6 to 7 Fire Damage"), never by affix names like "Smouldering", which the game doesn't show you.

## Check-up

**Check-up** (in the title bar and in the tray menu) is the place for "what should I improve?". It measures what your character can really do, with Path of Building's own engine on your latest save. It takes a few seconds and doesn't ask Claude anything.

![The check-up page](images/hud-checkup.png)

- **Why you die:** the biggest single hit you survive for each damage type, weakest first, next to one big hit from an ordinary enemy, a boss and (from area level 65) an endgame boss. Below it, what causes it: resistances under their maximum, little evasion, armour or block, low recovery, empty slots.
- **Why your damage is low:** what each support gem really adds (the skill calculated without it; for projectile attacks with enemies 6 m away, unless you set a distance in Path of Building), supports that add no damage, missed hits, running out of mana, and attributes or Spirit you're short of. A skill that reads 0 DPS because of what you wear (no usable weapon, no shield) comes with Path of Building's reason. Click **change** to look at another skill.
- **Settings and wasted points:** Path of Building counts some things as 0 until you type a number in its Configuration tab, such as your Rage or Wind Dancer's stages. The page names the setting and gives your numbers with 0 and with the maximum. It also names passives that only inflict or strengthen Withered when your build gains nothing from it, and says when a jewel socket is empty.
- **Best fixes:** VISR tries hundreds of real changes and lists up to five that help most, for both survival and damage: a good (not perfect) mod in an open slot or instead of the weakest one, a better support gem, a jewel for an empty socket, or a notable passive within 5 points. "or Belt, Gloves" means the same mod helps about as much there.
- **Better supports for all your skills** looks at up to five of your damage skills, the basic attack included. For each one it shows the best other support, its damage gain, the game's own text for it (so you see a catch like "causing that area to be smaller") and which support it would replace. Only tiers you already use and colours you have room for are tried. It starts when you click it and takes about 2 seconds per skill.
- **After a death**, the game's Death Recap shows which damage killed you. Click that type next to **Just died?** and VISR looks for fixes against that hit only. Click it again to go back to all fixes. VISR can't see the recap itself, and it never opens anything during a fight.
- **Where you die:** your own deaths of the last 7 days per area, from the game's log (as far back as its last 2 MB). Party members' deaths don't count. Needs the game in English.
- **Ask Claude which first** sends the measurements with your build notes to Claude, which picks an order and says how to do each step. It also sees what each skill reserves, so it can say which to switch off when you're short of Spirit.
- **Compare with your build guide** asks Claude about the gaps between your character and your guide: see [What next?](#what-next).

Good to know:
- Open it again and you see the last measurement, unless your save, the gear you marked, your area or your deaths changed since. **Check again** always measures anew.
- It needs Path of Building 2 and a recent import. Items you marked with **I equipped this** count, but no other mods are tried on them until your next import.
- Enemy hits are Path of Building's estimates for a standard enemy at your area's level. Real bosses have attacks that hit harder or softer.
- The resistance penalty follows the act in your game log, whatever Path of Building is set to.
- Mods with movement speed, Spirit or attributes are never offered for replacing. Uniques, corrupted items, flasks, charms and jewels are left alone.
- A support that adds no damage may still do something useful, such as piercing. Swaps that give one up say so.
- Supports you can only use now and then, like Hit and Run, aren't suggested: Path of Building counts their gain but not the wait.

## What next?

Click **Compare with your build guide** at the bottom of the Check-up page (or **What should I do next?** in the Gear view). You don't have to wait for the measurements. VISR looks at your whole character and asks Claude for the gaps between it and your build guide, ranked by return on effort:

```
NEXT STEPS
Cold resistance is 34% after the Act 3 penalty: your biggest gap.
1. Boots (cheap)
+ Beast Track gives only 15% movement speed and no cold resistance
~ look for: 20%+ movement speed, +25% cold resistance, +40 life; Laced Boots or better
2. Ring 2 (medium)
...
> Put a Lesser Glacial Rune in your boots' open socket now.
```

For this, VISR gives Claude, on top of what it gets for an item check:
- **What each equipped item adds**: Path of Building compares your build with that slot holding a plain copy of the same base. A slot that adds little is the cheapest place to gain. For flasks it's what they recover, and the best flask base you can use.
- **Every mod's tier** on your equipped items, the best tier that exists, and the best you can find at your current area level. An item already at the best tier that drops now isn't worth chasing yet.
- **Stronger bases** you can already wear, and your skills and supports.

Steps are ranked big gain on a real gap divided by cost (cheap / medium / expensive). Defence floors come first (uncapped resistances, life for your act), then requirements and sustain, then damage, then gems. Only things you can use now, or within a few levels, are suggested. Ask follow-ups under the answer ("what would it cost to fix cold res?").

## Crafting (F3)

Press **F3** on an item to start a crafting session. Claude decides whether the item is worth crafting on, then gives up to five steps with odds. Steps go **cheapest first** by today's prices, so a cheap step tells you whether the item deserves more currency, and each step says when to stop ("stop if it misses life"). A step that costs more than an Exalted Orb never comes before an Exalt the item can still take, unless the cheaper step would make it impossible (an essence or Regal needs a Magic item; a reforge locks the item), and then the answer says why. The Artificer's Orb and rune come **last**, because a socket is wasted on an item that bricks later. When the chance of a useful mod per orb is low and the expected cost is more than the upgrade is worth, Claude says to stop or sell.

| Plan | Meaning |
|---|---|
| **CRAFT** | Worth currency; numbered steps follow |
| **USE AS IS** | Fine already, or crafting won't improve it enough |
| **SALVAGE** / **SELL** | Not worth crafting; break it down or sell it |

### Goals, budget and routes

With market prices on (**Use live market prices** in Setup), a panel above the answer shows the plan in numbers:

![A crafting plan with goals, budget and routes](images/hud-craft.png)

- **Aim for:** two or three mods VISR suggests, each with the lowest roll that counts. Click one to change its roll, swap it for another mod or remove it. **+ add a mod** lists everything the base can roll. On armour and jewellery VISR suggests life (not with Chaos Inoculation), the elemental resistances you're short of, and movement speed on boots. On weapons and quivers it suggests the mods that add most damage to your build in Path of Building, or, without Path of Building, your skills' damage type.
- **If it lands:** what the finished item would change for your character compared with the one you're wearing, worked out by Path of Building before you spend anything. If a line only works at times or at a distance, it adds your damage then. It shows the two biggest gains and the biggest loss, or says the item would be no better. VISR counts the lowest rolls that meet your goals, so the real item is usually at least that good; for a goal like "fire or cold resistance" it counts the one that helps you less. Mods already on the item count too, unless the goals need their place. Damage, survival and movement speed count; Spirit, attributes and item rarity don't. Without a Path of Building save or its engine, the line isn't there. A weapon or armour below 20% quality counts as raised to 20%, and the line says so.
- **Budget:** the most this item may cost, in Exalted Orbs. Click it to change it; VISR remembers it.
- **Routes:** up to three ways to get there, each with its chance, average cost and worst case. A dearer route is only listed if it clearly raises the chance. Claude's pick is marked.

After you change a goal or the budget, the routes update at once. Click **Ask Claude about this plan** when you want new advice.

A `*` means the mod changed since its odds were measured. When VISR can't calculate a chance, it says why: nobody has measured jewels, and on high item level swords, maces, talismans, wands and foci too many mods are new. Some single mods have no odds either, such as critical hit chance on weapons. The panel also says so when no budget reaches a goal, for example because a weaker mod of the same kind is on a Magic item. Bones, Forgemarks and alloys aren't in the routes; Claude can still suggest them.

### After each step

Do the first step in game, hover the **same item** and press **F3 again**. VISR recognises it, even after it goes from Magic to Rare and changes its name, and sends Claude the whole history: every earlier state, the advice given, and the item now. Each step's answer says what your step did, how the item now compares with your equipped one, and:

| Next | Meaning |
|---|---|
| **KEEP GOING** | The next step is worth it (with odds and expected cost) |
| **EQUIP IT** | It already beats what you're wearing |
| **STOP** | More currency isn't worth it compared with what you have |
| **SALVAGE** / **SELL** | It can't become useful |

The panel then shows the new chance, what the step cost and the budget left. VISR works the cost out from what changed on the item and the orb Claude named, so it can be off if you did something else: click the amount to correct it.

For crafting, VISR also tells Claude every essence (Lesser to Perfect), rune and soul core that fits this item type at your level, Vaal Orb outcomes, desecrated (Abyssal) mods the base can get, and, with the price feed, what each orb, omen, essence, rune, Abyss bone and reforging material costs now.

The game doesn't copy items that sit in a crafting window such as the Reforging Bench. Move the item to your inventory, press F2/F3, then put it back.

A session ends when you F3 a different item (another base or item level, or none of the same mods), click **End this crafting session**, or after an hour without a step. The footer shows the step number.

## Gems

Press **F2** on a gem:

| Gem | What VISR works out |
|---|---|
| **Uncut support gem** | Every support of that tier or lower that fits each of your skills by the game's skill-type rules and isn't on that skill yet (for each skill, only the best tier of each family). The same support can go on several skills. Same-family upgrades (e.g. Magnified Area I → II) and other kinds of the same tier (e.g. Fire for Lightning Mastery) are flagged as replacements. |
| **Uncut skill / spirit gem** | Which of your gems it can level (Spectres and Companions too), and the character level that gem level needs; new skills or persistent buffs it can make for your weapon. |
| **Support gem** | Which of your skills it fits and what it would replace. |

For support gems, cut or uncut, Path of Building calculates what each one does to the damage of up to three of your skills, the ones that deal the most: in a free socket, or instead of the one it replaces. The advice names that figure. It leaves out what isn't damage, such as area or more targets, and effects that need a condition.

You always get your support capacity per colour (one support per 5 Str/Dex/Int), and your Spirit with how much of it is still free. Gems that reserve Spirit are listed with what they reserve, so the advice doesn't suggest one you have no room for (minion gems reserve per minion and are listed without a figure).

The verdict is **CUT … ON …**, **LEVEL …**, **SOCKET ON …**, **SAVE IT** or **SELL**. Gem tiers come from the game data, not from the I/II/III in their names, because those don't match.

PoB sometimes misses skills it doesn't know yet, for example new gems before a PoB update. VISR spots skills your build profile mentions that PoB lacks, and never suggests re-making a gem you already own.

## Steps that can't be undone

When an answer tells you to corrupt an item or to use a socket-bound rune, VISR itself adds a red line at the top: **Can't be undone**. That check is VISR's own and doesn't depend on Claude mentioning it. Claude can still be wrong, so read the item once more before a step like that.

## Follow-up questions

Under every answer there's an **Ask a follow-up** box. Click it, type, for example "what if I put a Desert rune in it?" or "is it worth an Exalt?", and press **Enter**. If your PoB save changed since the first answer, Claude gets what's different (gear, runes, gems, passives, stats) and leaves out what you've already done.
- VISR takes keyboard focus only while you type, and hands it straight back to the game on Enter or Esc.
- Claude gets the same item and context plus the earlier answers.

## I equipped this

VISR only knows your gear from your PoB save, and PoB only learns about new gear when you re-import. Under every item check there's a link for each slot the item fits, e.g. **Equipped in Ring 1 · Equipped in Ring 2**. Click the one you put it in. A weapon has one link per weapon set: **Weapon 1** and **Weapon 1 Swap**. A jewel has one per socket on your passive tree, with the jewel that's in it now; it needs Path of Building's engine.

From then on VISR treats that item as worn:
- in the equipped gear Claude is told about,
- in Path of Building's calculation, which is recalculated with it,
- on the welcome screen and in the **Gear** view, marked *(marked in VISR)*.

It stays that way until your PoB save shows a different item in that slot, i.e. until you've re-imported. Saving PoB for other reasons (like a config change) doesn't undo it. **Gear → Undo the items marked in VISR** goes back to the save. VISR never changes your PoB files; the marks live in `swaps.json` in VISR's folder.

## Flag this answer

When an answer is wrong (it misjudged your resistances, picked the wrong slot, missed a better option), click **Flag this answer** and say in a few words what was wrong. VISR saves the item, everything it sent Claude and the answer to `flagged/` in its folder.

Those files stay on your PC. They're the raw material for VISR's answer test set: real cases that every change to VISR's instructions can be checked against. If you share them with the maintainer, check them first; they contain your build.

## The HUD

- **Docking:** the HUD sits against the right edge of the screen the game is on and moves left to sit beside the inventory panel while that's open.
  - VISR can't see the screen, so it follows your key presses: **I** toggles the inventory, **Esc** and **Space** close it, and F2 counts as open.
  - If it gets out of step, press I twice or Esc.
- **Title buttons:**
  - **Check-up**: why you die and what helps most. See [Check-up](#check-up).
  - **History**: your last 10 answers; click one to reopen it. The newest one of this session comes back with its links and the follow-up box, so you can still press **I equipped this** after looking at another page.
  - **Gear**: what PoB thinks you're wearing, your jewels and empty jewel sockets, plus sync warnings.
  - **Char**: opens your build profile.
  - **Setup**.
  - **Clear**: shrinks the HUD to a one-line strip and stops an answer that's still coming in.
  - **–**: hides it; F4 shows it again.
  - **✕**: quits VISR.
- **Footer:** the model and how long the answer took, which PoB save was used and how old it is, and any sync warnings.
- **Out of the way:** the HUD hides while another program is in front and comes back with the game. Showing it from the tray while you're elsewhere keeps it up until you return to the game.
- **See-through:** slightly, by default. Change `window.opacity` (1.0 = solid).
- **Auto-hide** (tray menu): hide 15, 30 or 60 seconds after an answer.

### Tray menu
- **Show / hide**
- **Restart to install update** (when one is waiting)
- **Update available: see what's new** (when a check found one)
- **New game data: see what's new** (when a check found some; see [Updating](install.md#from-visr))
- **Check-up**
- **History**
- **Setup**
- **Auto-hide**
- **Start with Windows / Start on login**
- **Updates**: check now, check once a day (off by default), go back to the previous version. See [Updating](install.md#updating).
- **Open VISR folder**
- **Quit VISR**

## Keeping PoB in sync

VISR compares your PoB save with the game log. It warns you on the welcome screen, in the **Gear** view and in the footer when:
- you've levelled past the PoB save,
- you've played since the PoB save and it's more than 2 hours older (your gear may have changed),
- PoB's resistance penalty doesn't match your act,
- a quest reward from an area you've cleared isn't counted in PoB,
- a skill in your build profile is missing from PoB.

Fixed something? Save in PoB and click **Check again** on the welcome screen, or wait about 30 seconds and it checks by itself. Click the **V I S R** title to get back to that screen.

Claude gets the same facts and corrects for them where it can. Between imports, use [I equipped this](#i-equipped-this). The full fix is to re-import into PoB and save; see [Install: getting your character into PoB2](install.md#getting-your-character-into-path-of-building-2).

## Prices (optional)

For uniques, VISR can tell Claude what the item sells for. A non-upgrade unique then gets "sell it, worth about 3 Exalts" instead of just DOWNGRADE. F2 on currency shows its value at once.

**To turn them on:** tick **Use live market prices** in Setup. It's off by default.

- F2 on currency, runes, omens, essences and the like also shows what your whole stack is worth.
- **Trend:** how much the price went up or down this week. It's counted in Divine Orbs, because Exalted Orbs lose value during a league (a Divine Orb itself is counted in Chaos Orbs).
- **A rough price:** few of the item are for sale or traded, or its price jumps around from day to day. VISR then shows no trend.
- **Gems:** price lists only have uncut gems, so VISR estimates a cut one. The Hooded One can turn it back into an uncut gem of the same level, so it's worth about as much as that one; for added sockets and quality VISR shows what they cost to make. Kalguuran skills, such as Rain of Blades, are crafted at Remnants instead and usually sell for only a few Exalted Orbs, even at level 20. For a corrupted gem the estimate is rough. Level and quality that your gear adds don't count: VISR reads the gem's own.
- The list has no corrupted uniques, so for a corrupted one VISR says the price is for an uncorrupted one.
- Runeforged and Runemastered uniques have their own price: they can cost many times the plain version. One that isn't listed shows no price.
- Prices update on their own, without a new VISR version. A scheduled job in VISR's repository reads poe.ninja and publishes a small price list. VISR downloads that list about once an hour while the game is in front.
- The start screen shows how old the prices are. GitHub sometimes runs the job late; when prices are more than 6 hours old, VISR says so there and tells Claude to treat them as rough.
- Prices are for the current challenge league (the start screen names it).
- To use your own list instead, see [Development: price feed](development.md#price-feed).

Rares are never priced: random rares can't be priced from an index.

## Tips
- **Keep PoB current.** Most odd answers ("it says I'm wearing a ring I sold") come from an old PoB save. Click **I equipped this** when you swap gear, and re-import **items** in PoB now and then.
- **Write a good build profile.** One or two guide links plus "I'm in Act 3, short on cold res, want more attack speed" makes answers noticeably sharper. You can edit `character.md` directly.
- **Ask follow-ups** rather than re-pressing F2 when you want a different angle.
- **F3 after every crafting step**, even a bad one. Claude plans the next step from what actually happened.
