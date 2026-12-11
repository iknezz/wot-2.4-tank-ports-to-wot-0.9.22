param([string]$GameDir = (Split-Path -Parent $PSScriptRoot))
& (Join-Path $PSScriptRoot 'ported_mods_engine.ps1') -Action remove -ModId techtree_filler2_ports -ModRoot $PSScriptRoot -GameDir $GameDir
