param([string]$GameDir = (Split-Path -Parent $PSScriptRoot))
& (Join-Path $PSScriptRoot 'ported_mods_engine.ps1') -Action install -ModId wot_ui_fixes -ModRoot $PSScriptRoot -GameDir $GameDir
