param([string]$GameDir = (Split-Path -Parent $PSScriptRoot))
& (Join-Path $PSScriptRoot 'ported_mods_engine.ps1') -Action remove -ModId tier_xi_ports -ModRoot $PSScriptRoot -GameDir $GameDir
