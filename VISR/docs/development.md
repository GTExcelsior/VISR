# Development

- [Running from a checkout](#running-from-a-checkout)
- [Tests](#tests)
- [Project rules](#project-rules)
- [Game data](#game-data)
- [Builds and releases](#builds-and-releases)
- [Going public](#going-public)
- [Price feed](#price-feed)
- [Changing Claude's behaviour](#changing-claudes-behaviour)

## Running from a checkout
```sh
# Windows
py VISR.pyw
# Linux
./start.sh
```
Your personal files (`config.json`, `character.md`, `history.json`, logs, caches) are git-ignored.

## Tests
```sh
pip install pytest                    # plus requirements-linux.txt on Linux
python -m pytest -q tests
```

| Test file | Covers |
|---|---|
| `test_core.py`, `test_features.py` | Prompts, PoB save parsing, game log, sync warnings, gem advice, prices, history |
| `test_items.py`, `test_tree.py` | Item facts and passive tree from `pob_data.json` |
| `test_checkup.py` | The build check-up: its measurements with the real PoB engine, picking the best fixes, and the page's text |
| `test_craft.py` | Crafting routes, goals, the finished item, budget and what each step cost |
| `test_plan.py`, `test_builds.py` | What next?, the playbook and the build notes |
| `test_swaps.py` | "I equipped this" |
| `test_pob_engine.py` | Lua rewriter, the ctypes LuaJIT binding, and the real PoB engine. The engine tests need PoB2 code: set `VISR_POB_SRC` to a PoB2 `src` folder (CI clones one) or have PoB2 installed. They skip without it. |
| `test_source_mode.py` | Source bundles and updates, first-run package install, tray menu; the Win32 tray and process helpers on Windows |
| `test_update.py` | The online updater: which releases count, and refusing a bad address, redirect, size, checksum, version or bundle; going back a version. Offline: a stand-in answers for GitHub. |
| `test_data.py` | Newer game data: when it's offered, refusing odd, damaged or half-empty files, falling back to the built-in data, and what the build says has changed |
| `test_release.py` | The release steps in `tools/release.py`: tag names, tags outside `main`, release notes, the version stamp |
| `test_docs.py` | This documentation: settings, buttons, tray menu, modules and rules files are all described, and links work |
| `test_patch_notes.py` | Which GGG patches count as new, and reading their text |
| `test_check_glibc.py` | The check that the Linux build runs on glibc 2.38 |
| `test_portable.py` | Paths and self-update of the frozen builds |
| `test_app_smoke.py` | Builds the real HUD and drives checks, updates and Setup with Claude and GitHub stubbed out. Needs Windows or an X display: `xvfb-run python -m pytest tests/test_app_smoke.py`. |
| `tests/e2e/linux_e2e.py` | End to end under Xvfb: a fake game window, a fake `claude`, real hotkeys, clipboard and a typed follow-up. Runs against the source install or a built binary. |
| `tests/e2e/windows_e2e.py` | The same idea on Windows, with real mouse and keyboard input against the built `VISR.exe`: F2, clicks on VISR, a typed follow-up, Alt+Tab, F4, and who has the keyboard after each. Every build runs it. It needs an unlocked desktop and moves the mouse, so don't use the computer while it runs. |
| `tests/e2e/windows_start.py`, `test_windows_start.py` | Starts the built `VISR.exe` in an empty folder: the window must open and it must keep running without errors in `visr.log`. The second file tests that check with stand-in programs. |

To get PoB2 code for the engine tests:
```sh
git clone --depth 1 --filter=blob:none --sparse https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2 pob2
git -C pob2 sparse-checkout set --no-cone '/src/*' '!/src/TreeData/*/*' '/src/TreeData/*/tree.lua' /runtime/lua/ /runtime/lua51.dll
VISR_POB_SRC=$PWD/pob2/src python -m pytest -q tests/test_pob_engine.py
```

## Project rules
These are design constraints, not style preferences. Please keep them.

1. **Game rules.** One manual key press sends one game action and reads the clipboard once. No timers acting on the game, no screen reading, no memory reading, no client changes.
2. **Facts over model memory.** Anything that can be looked up (stats, tiers, pools, gem data, PoB numbers) is computed and handed to Claude. Claude is never asked to recall game data.
3. **Claude gets the fewest tools possible.** Checks get none. Only build-profile creation gets the web tools.
4. **Windows and Linux stay in step.** Every feature is shared code or has both platform implementations. They can differ where the OSes do (e.g. Smart App Control only exists on Windows), but not in what the user gets.
5. **No unsigned compiled code on Windows when running from source.** Pure-Python dependencies only (`requirements.txt`), so Smart App Control lets VISR run.
6. **The user's files are theirs.** Updates may only contain code and data files and never the player's own (`USER_FILE_PATTERNS`); personal files stay git-ignored.
7. **The documentation is part of every change.** What a change adds, renames or removes is updated in `docs/` and the READMEs in the same pull request, pictures included. `test_docs.py` catches part of that.

## Game data
`pob_data.json` is generated, never edited by hand:
```sh
python tools/build_pob_data.py <PoB2 checkout> pob_data.json
```
It reads PoB2's gem, skill, quest-reward, mod, base, essence, liquid emotion, rune, flask/charm/jewel, corrupted and desecrated mod tables, and the passive tree. Bases and skills that share a name are kept together under it (`same_name`, `by_skill`), and passives list what they turn into for a class or ascendancy. The script fails if a section is missing, so a partial checkout can't replace good data. CI rebuilds it from PoB2's dev branch on every build, and weekly.

Mod weights go in afterwards, under `weights` in the same file (so every VISR build ships and accepts them):
```sh
python tools/build_weights.py <sheet id | .xlsx | text export> pob_data.json --into [--fallback git:HEAD:VISR/pob_data.json]
```
The source is Krakenbul's public "WEIGHTS + ILVLS" sheet (Prohibited Library Discord, pinned in #poe2-recombinator-chat): its WEIGHTS and IDS tabs give a weight per base category and game mod id. With a sheet id, the script downloads it as .xlsx (`openpyxl`, `certifi`) and reads the patch from the sheet's title. CI runs it after `build_pob_data.py`; if the fetch fails, `--fallback` keeps the weights from the last commit. `visr_items.weight_key` maps a base to the sheet's category, and `BORROW` lists the 1.0 weapon types that borrow averaged weights. Credit for the weights is in `NOTICE.md`.

The same step lists the measured mods that differ in today's game data (`weights.changed`), by comparing them with the fingerprints in `tools/weight_mods_0.4.json`. When the sheet moves to a new patch, make a baseline for it from PoB2's `src/Data/ModItem.lua` of that patch: `python tools/build_weights.py --baseline <ModItem.lua> <patch> pob_data.json`. Without one, VISR only says the odds may have changed.

**Players get new facts without a new version.** `python tools/pack_data.py <folder>` packs `pob_data.json`, `playbook_rules.md` and `builds_rules.md` into one file with a description of what changed since the last published one. The Windows build runs it, and `publish` puts the result on `visr-dist`, where VISR looks (`visr_data.py`). So a merge to `main` that touches these files reaches players at their next check. While the facts stay the same, a build publishes the same file again, so a VISR that already offers it can still get it. Two rules follow:
- **Raise `FORMAT` in `visr_data.py`** when the code starts to need something in these files that an older VISR doesn't have or reads differently. Older versions then keep their own data until they're updated. New entries in existing tables don't need it.
- **Write new facts in the playbook's "Changed in" section as whole lines:** players see new lines there word for word.

The optional PoB2 patch lives in `pob2-patch/` (patch file, README, Windows switch-over script). Its tests run with PoB2's own busted runner in a PoB2 checkout with the patch applied, or with `tools/test_pob_patch.sh <PoB2 checkout>` on Linux.

## When GGG releases a patch
`python tools/patch_notes.py <last post id>` prints every patch note newer than the last one checked; `--days 3` prints those of the last three days. Claude runs it regularly (set up outside this repository) and follows these steps. They work by hand too.

1. **Is it handled already?** Look for a pull request, open or closed, that names the post's number.
2. **Read all of it** and compare each line with what VISR says or does:
   - Numbers, names or mechanics in the rules files (`playbook_rules.md`, `crafting_rules.md`, `gem_rules.md`, `rules.md`): search them for every changed skill, ailment, currency and keystone.
   - Builds in `builds_rules.md`: a nerf, buff or fix to a skill, passive, support or unique they name. Update the text and its `As of:` date.
   - Crafting: orbs, omens, essences, bones and benches (`visr_craft.py`, `visr_items.py`, `SLOT_MATERIALS`).
   - The game's own text: item copy, `Client.txt`, windows and hotkeys. These can break VISR's code.
   - Bases, mods, gems and passives: these come from PoB2, so `pob_data.json` is never edited by hand. When the notes give exact old and new values and PoB2's dev branch doesn't have them yet, add them to `AHEAD` or `AHEAD_BASES` in `tools/build_pob_data.py`. They stop doing anything once PoB2 has caught up, and the build log then says the lists can be emptied. For the rest, wait for PoB2 and rebuild.
   - How often mods roll ("appear 25% more often"): `REWEIGHTED` in `tools/build_weights.py`, which corrects the community's older measurements.
3. **Nothing affected** (most hotfixes only fix crashes): change nothing.
4. **Something affected:** fix exactly that in one pull request, with the post's number and date as the source, a test where code or data changes, and the docs. Notes describe what GGG meant to change; if the game data disagrees, say so instead of guessing.
5. **Reaching players:** facts in `pob_data.json`, `playbook_rules.md` and `builds_rules.md` go out with the merge, as new game data. Changes to code or to the other rules files need a release, after the owner's OK.

## Builds and releases
The **VISR build** workflow (`.github/workflows/visr-build.yml`) runs on every push to `VISR/**`, weekly (Wednesday), and on demand:

| Job | What it does |
|---|---|
| `version` | On a tag, refuses it unless it's `visr-vX.Y.Z`, its commit is on `main` and `CHANGELOG.md` has notes at the top. Every other job that builds or publishes waits for it. |
| `windows` | Refreshes `pob_data.json`, runs all tests (the PoB engine with PoB's own `lua51.dll`), builds `VISR.exe` with PyInstaller, starts it to see that its window opens and it keeps running, and makes `VISR-src.zip` and the game data for older versions |
| `linux` | Refreshes `pob_data.json`, runs the tests under Xvfb, builds the `VISR` binary, runs the end-to-end test against it |
| `pob2-patch` | Applies the optional PoB2 patch to PoB2's dev branch and runs its tests. It doesn't hold back the builds. |
| `publish` | Only on `main` and release tags. Force-pushes `VISR.exe`, `VISR`, `VISR-src.zip`, their `.sha256` files and the game data to the `visr-dist` branch, and refuses to if the Windows build files are missing. On a release tag it also creates the GitHub Release (both builds must pass): a draft first, then the files, then it's published. |

A newer build of the same branch cancels the one still running, so `visr-dist` always ends up with the newest. Release builds are never cancelled.

How the workflows are kept safe:
- **Least privilege.** The build and test jobs run code from outside this repository (PoB2's dev branch, PyPI packages), so they get a read-only token and leave no credentials on disk. Only `publish`, which runs none of that code, can write.
- **Pinned actions.** Every action is pinned to a commit, and only GitHub's own actions are allowed (Settings → Actions → General). Dependabot (`.github/dependabot.yml`) opens a pull request when an action or a pinned Python package has an update. Pull requests don't run the workflows, so test an action update before merging it: Actions → **VISR build** → **Run workflow**, and pick its branch. A build of another branch only tests, it publishes nothing.
- **No pull request triggers.** The workflows run on pushes to `main`, tags, a schedule and on demand.

**Before a fork's first release:** turn on Settings → General → Releases → **Enable release immutability**. VISR only installs from immutable releases, and the setting doesn't apply to releases made before it. The repository also has to be public: VISR asks GitHub without signing in, so for a private one it finds no release.

**Making a release:**
1. Add a `## ` section with the version's notes at the top of `CHANGELOG.md`, and merge it to `main`. The section becomes the release notes. VISR's update view shows the first 1,200 characters, so put the most important change first.
2. Run the tests the way the release build does, with the version stamped in, and delete the stamp again. Builds of a branch and of `main` have no version, so they don't show what only a release would break:
   ```sh
   GITHUB_SHA=$(git rev-parse HEAD) VERSION=1.0.0 python tools/release.py stamp
   python -m pytest -q tests
   rm build_info.json
   ```
3. Tag that commit on `main`:
   ```sh
   git switch main && git pull
   git tag visr-v1.0.0 && git push origin visr-v1.0.0
   ```

The build stamps the version from the tag into `build_info.json` on Windows and Linux, and VISR compares that with the latest release. A published release can't be changed: fix a mistake with a new version. If the release step fails before publishing, it deletes its draft, and you can re-run the job. If the tests fail on a tag, nothing is published: fix it on `main` and tag the next number (1.6.0 was skipped this way).

The tag check lives in the workflow file of the tagged commit, so it stops mistakes, not someone with write access. Limit who can create `visr-v*` tags with a ruleset (see [Going public](#going-public)).

**Update bundles must install on older builds.** The earliest builds (from before the first public release) refuse an update containing a file name they don't know, so every bundled file must match the old patterns (a test lists them). Give a new rules or knowledge file a `*_rules.md` name, or put it under `docs/`.

The workflows use GitHub-hosted runners, which is how VISR's own builds and price feed run. A private fork can use self-hosted runners instead by setting the repository variables `VISR_RUNS_ON` (Windows build and publish) and `VISR_LINUX_RUNS_ON` (Linux build and price feed) to JSON label lists, e.g. `["self-hosted","Windows","visr"]`. Self-hosted runners and a public repository are a risky mix: read [Going public](#going-public) first.

Local builds:
- `tools/build_linux.sh`: the Linux binary.
- `python tools/make_bundle.py VISR-src.zip`: the source bundle.

`build_info.json` (commit, date, which game data and, for a release, version) is written by CI (`tools/release.py stamp`) and shown on the start screen, in the tray tooltip and in update messages. Without it, VISR counts as a development copy and doesn't look for updates.

## Going public
VISR's own repository, `GTExcelsior/VISR`, is public. To do the same with a private fork:
1. Switch the repository to public (Settings → General → Danger zone).
2. Turn on **Private vulnerability reporting** (Settings → Security), which `SECURITY.md` relies on, and protect `main`.
3. Check where builds run **before** switching to public (VISR's own use GitHub-hosted runners). GitHub advises against self-hosted runners on public repositories: anyone can fork the repository, add a workflow of their own that asks for a `self-hosted` runner and open a pull request. The workflows in this repository having no `pull_request` trigger doesn't prevent that, because a pull request brings its own workflow files. The only thing between such a pull request and the runner machine is the approval setting below.
   - **Safest: GitHub-hosted runners** (free for public repositories). Delete the variables `VISR_RUNS_ON` and `VISR_LINUX_RUNS_ON` and remove the runners under Settings → Actions → Runners.
   - **If you keep self-hosted runners:** set Settings → Actions → General → *Approval for running fork pull request workflows from contributors* to **Require approval for all external contributors**, and never approve a run without reading what the pull request changes under `.github/`. Run each runner in a throwaway container or virtual machine that can't reach the rest of your network and holds no credentials. Anyone who can push can run code on those machines, so give write access to no one else.
4. In Settings → Actions → General, set *Workflow permissions* to **Read repository contents** and leave *Allow GitHub Actions to create and approve pull requests* off. The workflows ask for the write access they need themselves (only the publish job has it).
5. Turn on secret scanning with push protection and Dependabot alerts (Settings → Security), and add a ruleset for `main` and for `visr-v*` tags that blocks force pushes and deletion. For the tags, also restrict who can create them.
6. Workflow logs from before the switch become public with it. Delete old runs you don't want read (Actions → a run → ⋯ → Delete workflow run).
7. Turn on release immutability, then tag `visr-v1.0.0` to publish the first release (see [Builds and releases](#builds-and-releases)).

## Price feed
The **VISR price feed** workflow (`.github/workflows/visr-prices.yml`) reads poe.ninja about once an hour (`tools/fetch_prices.py`) and publishes a compact `prices.json` to the `visr-data` branch, which holds one commit and is overwritten each time. VISR downloads it from there (`SHARED_PRICES_URL`) when **Use live market prices** is on, and never calls poe.ninja itself. The top of `fetch_prices.py` lists what a price holds, such as its trend this week.

GitHub starts only a few of the scheduled runs, often 4 to 8 hours apart. So each run on `main` also starts the next one: its `next` job waits in the environment `price-timer` and then starts the workflow again. Waiting uses no machine. The schedule only gets this going again if it ever stops, and poe.ninja is asked only when the published prices are at least 45 minutes old.

This needs one setting: **Settings → Environments → New environment**, name it `price-timer`, tick **Wait timer**, enter `50` and save. Without it the `next` job shows a warning and starts nothing, and prices update only on GitHub's schedule. To stop the hourly updates, disable the workflow under **Actions**. The repository variable `VISR_LEAGUE` picks another league. Only runs on `main` publish; run it by hand on a branch to test the fetch.

**Your own feed.** In a public fork, set `prices_url` in `config.json` to the same address in your fork. A private fork can publish to a secret gist instead:
1. Create a fine-grained GitHub token with only **Gists: read and write**. Add it as the Actions secret `VISR_GIST_TOKEN`.
2. Run the workflow once. It creates a secret gist described "VISR price feed" (see it at gist.github.com while signed in).
3. Set `prices_url` to `https://gist.githubusercontent.com/<your GitHub name>/<gist id>/raw/prices.json`. The gist id is the last part of the gist's address.

A secret gist is unlisted, not private: anyone who has the address can read it. It holds only prices. The token can change all of your gists, so give it an expiry date and nothing but the Gists permission.

The User-Agent poe.ninja sees includes `github.com/<repository owner>` as a contact.

## Changing Claude's behaviour
- **Answer format and judgement:** the rules files (`rules.md`, `crafting_rules.md`, `gem_rules.md`, `plan_rules.md`, `checkup_rules.md`, `profile_rules.md`).
- **Game knowledge:** `playbook_rules.md`. Keep it short (a test caps it at 800 words) and list a source for anything added. Re-check it against patch notes each league. `test_plan.py` compares the crafting materials VISR prices with PoB2's currency list, so a renamed one fails the build (rename it in `SLOT_MATERIALS` and the rules files). A new file read through `_resource()` must also be added to `tools/build_linux.sh`, the workflow's Windows build and `VISR.spec`; a test checks this. Keep the output format lines intact: the HUD parses `VERDICT:` / `PLAN:` and the `+ - ~ >` prefixes.
- **Build notes:** `builds_rules.md`, one section per popular build. `visr_builds.py` sends a section only when both the ascendancy and a skill in the PoB save match its `Applies:` line, so nobody gets another build's advice. Each section needs a source and an `As of:` date (Claude is told when it is over 60 days old), and `test_builds.py` checks every ascendancy and skill name against PoB2's data. Re-check them after a balance patch.
- **What Claude knows:** the prompt sections built in `visr_core.py`, `visr_items.py`, `visr_gems.py`, `visr_tree.py` and `visr_pob_engine.py`. Add facts there rather than instructions in the rules.
- `test_app_smoke.py` and `tests/e2e/fake_claude.py` show the stream format VISR expects from the CLI.
