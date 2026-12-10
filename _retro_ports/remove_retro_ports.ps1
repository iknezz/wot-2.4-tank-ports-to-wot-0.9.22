param([string]$GameDir = (Split-Path -Parent $PSScriptRoot))
& (Join-Path $PSScriptRoot 'ported_mods_engine.ps1') -Action remove -ModId retro_ports -ModRoot $PSScriptRoot -GameDir $GameDir
