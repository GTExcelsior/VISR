# Optional: patched Path of Building 2 (Refresh Everything)

A small change to [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2)
(MIT) that keeps your PoB save in step with the game with less clicking. VISR works without it;
with it, PoB can also refresh itself when you level.

This folder holds the change as one patch file, not a copy of PoB2. You keep a normal clone of
PoB2 and apply the patch to it.

## What the patch adds

- **A Refresh Everything button** on the Import/Export Build tab, next to the character
  dropdown. One click downloads the selected character once, imports the passive tree, jewels,
  items and skills, then saves the build. It replaces clicking "Passive Tree and Jewels", then
  "Items and Skills", then saving.
  - Uses PoB2's own sign-in and import code: one character request per click.
  - Overwrites the passive tree without the confirmation the tree button shows, and saves the
    build file without asking (a build with no file yet gets the usual Save As popup).
  - Respects the "Delete" checkboxes and "Ignore weapon swap" under the import buttons.
- **Quest rewards and the resistance penalty survive imports.** PoB2's own tree import clears the
  tree first, including quest rewards you allocated that the import doesn't include, and replaces
  the resistance penalty with an estimate. With the patch, both stay as you set them, for the new
  button and for PoB2's own "Passive Tree and Jewels" button. Change a penalty you picked by hand
  when you reach a new act.
- **Automatic refresh when VISR asks.** VISR reads level-ups from the game log. When the build's
  own character has levelled past the save, VISR writes a small request file next to the save
  (`MyBuild.xml.refresh` for `MyBuild.xml`). While that build is open, PoB2 checks for the file
  every 3 seconds, deletes it and runs Refresh Everything; VISR then reads the new save.
  - It only refreshes the character the build was last imported from, at most once a minute.
  - It waits while the build has unsaved changes, and for you to sign in if PoB2 isn't signed
    in. If it's signed in without a character list yet, it loads the list first.
  - Nothing happens while PoB2 is closed or another build is open; the request waits.
  - Turn it off with `"pob_auto_refresh": false` in VISR's `config.json`.

The character dropdown's "lvl" label is from when PoB first loaded your characters and doesn't
change on refresh. The level at the top of PoB is the one that counts.

## Set up (once)

You need [Git](https://git-scm.com/downloads). In a terminal, from the folder you want PoB2 in:

```sh
git clone -b dev https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2.git
cd PathOfBuilding-PoE2
git -c user.name=me -c user.email=me@localhost am "<path to VISR>/pob2-patch/0001-Add-a-Refresh-Everything-button-to-character-import.patch"
```

Copy the patch file as a file; don't print it into a new file with PowerShell's `>`, which
changes its encoding and breaks it.

Start it with `runtime\Path{space}of{space}Building-PoE2.exe` (the name really contains
`{space}`). On Linux, run that program under Wine the way you run PoB2 now.

### Windows: make it your only PoB2 (optional)

`Use-Patched-PoB2.ps1` expects the clone at `%USERPROFILE%\PathOfBuilding-PoE2`. With both
copies of PoB2 closed:

```powershell
powershell -ExecutionPolicy Bypass -File "<path to VISR>\pob2-patch\Use-Patched-PoB2.ps1"
```

It points your PoB2 shortcuts (Desktop, Start menu, pinned taskbar) and the "Open in Path of
Building" web link handler at the patched copy, removes the installed copy's `Launch.lua`
argument from them (the patched copy finds its own), and renames the installed PoB2's folder to
`Path of Building Community (PoE2).disabled` so it can't run or update itself. Nothing is
deleted; your builds and settings stay where they are. Run it again with `-Undo` to put
everything back. VISR then uses the clone for PoB's own numbers too.

## Things that differ from the installed PoB2

Running PoB2 from a clone turns on its "dev mode":

- **No automatic updates.** Update by hand (below).
- **Settings and builds live in the clone's `src` folder.** To keep your existing builds, open
  Options and set the build path to `Documents\Path of Building (PoE2)\Builds`. **Then point
  VISR at the same folder** (Setup, or `pob_build_dir`): VISR reads, and asks for refreshes in,
  the folder it's set to.
- **It saves the open build when you close it.** You sign in to Path of Exile once more.

## Update to the latest PoB2

```sh
git pull --rebase origin dev
```

This brings in PoB2's changes and puts the patch back on top. The patch is one new file
(`src/Modules/ImportRefreshAll.lua`) plus two lines in `src/Classes/ImportTab.lua`, so a
conflict is rare; `git rebase --abort` undoes a failed one.

When VISR's changelog mentions a **new patch file**, replace the old patch instead. This also
throws away any other changes you made to PoB2's code (builds and settings stay):

```sh
git fetch origin dev
git reset --hard origin/dev
git -c user.name=me -c user.email=me@localhost am "<path to VISR>/pob2-patch/0001-Add-a-Refresh-Everything-button-to-character-import.patch"
```

## Tests

`spec/System/TestImportRefreshAll_spec.lua` (in the patch) covers the button, the kept
rewards and penalty and refresh requests, with PoB2's own test runner. VISR's build workflow
applies the patch to PoB2's dev branch and runs these tests on every build, and weekly (the
`pob2-patch` job); when it fails, update the patch for the new dev and replace the file here. To
run them yourself on Linux: `tools/test_pob_patch.sh <PoB2 checkout>`.
