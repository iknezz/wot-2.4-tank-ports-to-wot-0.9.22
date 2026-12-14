param([string]$GameDir = (Split-Path -Parent $PSScriptRoot))
& (Join-Path $PSScriptRoot 'ported_mods_engine.ps1') -Action install -ModId engine_updates -ModRoot $PSScriptRoot -GameDir $GameDir
