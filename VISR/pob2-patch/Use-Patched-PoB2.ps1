# Makes the patched Path of Building 2 clone replace the installed (official) one.
#   - Points every PoB2 shortcut (Desktop, Start menu, pinned taskbar) at the patched copy.
#   - Points the "Open in Path of Building" web link handler at the patched copy.
#   - Renames the official install folder to "...(PoE2).disabled" so it can't run or update itself.
# Your builds and settings are not touched. Run it again with -Undo to put everything back.
#
#   powershell -ExecutionPolicy Bypass -File "$HOME\Downloads\Use-Patched-PoB2.ps1"
#   powershell -ExecutionPolicy Bypass -File "$HOME\Downloads\Use-Patched-PoB2.ps1" -Undo

param([switch]$Undo)

$official = Join-Path $env:APPDATA "Path of Building Community (PoE2)"
$disabled = "$official.disabled"
$clone    = Join-Path $HOME "PathOfBuilding-PoE2"
$patched  = Join-Path $clone "runtime\Path{space}of{space}Building-PoE2.exe"

if (-not (Test-Path $patched)) { Write-Host "Patched PoB2 not found at $patched. Nothing changed."; return }
$running = Get-Process -ErrorAction SilentlyContinue | Where-Object {
    $_.Path -and ($_.Path -like "$official*" -or $_.Path -like "$disabled*" -or $_.Path -like "$clone*") }
if ($running) { Write-Host "Close Path of Building first (both copies), then run this again. Nothing changed."; return }

# The official program is the .exe in its install folder (the name may vary between versions).
$home_ = if ($Undo) { $disabled } else { $official }
$officialExe = Get-ChildItem $home_ -Filter "*.exe" -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -like "Path*Building*" } | Select-Object -First 1
if (-not $officialExe) { Write-Host "Official PoB2 program not found in $home_. Nothing changed."; return }
$officialExePath = Join-Path $official $officialExe.Name   # where shortcuts point when it's in place

if ($Undo) { $from = $patched; $to = $officialExePath; $workDir = $official }
else       { $from = $officialExePath; $to = $patched; $workDir = $clone }

# The official shortcut and link handler also pass the installed copy's Launch.lua as an argument.
# The patched copy finds its own Launch.lua, and would take a leftover argument for a build link
# it can't load ("Download information not found" on every start), so it's removed.
$officialLaunch = Join-Path $official "Launch.lua"
$launchArg = '\s*"?' + [regex]::Escape($officialLaunch) + '"?'

# 1. Shortcuts
$shell = New-Object -ComObject WScript.Shell
$folders = @(
    [Environment]::GetFolderPath("Desktop"),
    [Environment]::GetFolderPath("StartMenu"),
    (Join-Path $env:APPDATA "Microsoft\Internet Explorer\Quick Launch\User Pinned")
) | Where-Object { $_ -and (Test-Path $_) }
$changed = 0
foreach ($f in $folders) {
    Get-ChildItem $f -Recurse -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object {
        $lnk = $shell.CreateShortcut($_.FullName)
        if ($lnk.TargetPath -and $lnk.TargetPath -ieq $from) {
            $lnk.TargetPath = $to
            $lnk.WorkingDirectory = $workDir
            if ($Undo) { if (-not $lnk.Arguments) { $lnk.Arguments = '"' + $officialLaunch + '"' } }
            else { $lnk.Arguments = ([regex]::Replace([string]$lnk.Arguments, $launchArg, "", "IgnoreCase")).Trim() }
            $lnk.IconLocation = "$to,0"
            $lnk.Save()
            $changed++
            Write-Host "Shortcut updated: $($_.FullName)"
        }
    }
}
if (-not $Undo) {
    # Shortcuts an earlier version of this script already pointed at the patched copy may still carry the argument.
    foreach ($f in $folders) {
        Get-ChildItem $f -Recurse -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object {
            $lnk = $shell.CreateShortcut($_.FullName)
            if ($lnk.TargetPath -ieq $patched) {
                $changed++
                $clean = ([regex]::Replace([string]$lnk.Arguments, $launchArg, "", "IgnoreCase")).Trim()
                if ($clean -ne [string]$lnk.Arguments) { $lnk.Arguments = $clean; $lnk.Save(); Write-Host "Shortcut argument removed: $($_.FullName)" }
            }
        }
    }
}
if (-not $Undo -and $changed -eq 0) {
    $new = Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs\Path of Building (PoE2).lnk"
    $lnk = $shell.CreateShortcut($new)
    $lnk.TargetPath = $patched; $lnk.WorkingDirectory = $clone; $lnk.IconLocation = "$patched,0"; $lnk.Save()
    Write-Host "No PoB2 shortcuts found; made one in the Start menu: $new"
}

# 2. Web link handler ("Open in Path of Building" on build sites)
Get-ChildItem "HKCU:\Software\Classes" -ErrorAction SilentlyContinue |
    Where-Object { $_.PSChildName -notlike ".*" } | ForEach-Object {
        $key = Join-Path $_.PSPath "shell\open\command"
        if (Test-Path -LiteralPath $key) {
            $cmd = [string](Get-Item -LiteralPath $key).GetValue("")
            if ($cmd -and $cmd.IndexOf($from, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
                $newCmd = [regex]::Replace($cmd, [regex]::Escape($from), $to.Replace('$', '$$'), "IgnoreCase")
                if (-not $Undo) { $newCmd = [regex]::Replace($newCmd, $launchArg, "", "IgnoreCase") }
                Set-Item -LiteralPath $key -Value $newCmd
                Write-Host "Link handler updated: $($_.PSChildName)"
            } elseif (-not $Undo -and $cmd -and $cmd.IndexOf($patched, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
                # already switched by an earlier version of this script: only drop the leftover argument
                $newCmd = [regex]::Replace($cmd, $launchArg, "", "IgnoreCase")
                if ($newCmd -ne $cmd) { Set-Item -LiteralPath $key -Value $newCmd; Write-Host "Link handler argument removed: $($_.PSChildName)" }
            }
        }
    }

# 3. The official install folder
if ($Undo) {
    Rename-Item $disabled (Split-Path $official -Leaf)
    Write-Host "Official PoB2 is back: $official"
} elseif (Test-Path $official) {
    Rename-Item $official (Split-Path $disabled -Leaf)
    Write-Host "Official PoB2 disabled (renamed to $disabled)."
}
Write-Host "Done."
