param([string]$GameDir = (Split-Path -Parent $PSScriptRoot))
& (Join-Path $PSScriptRoot 'ported_mods_engine.ps1') -Action install -ModId tank_ports -ModRoot $PSScriptRoot -GameDir $GameDir
