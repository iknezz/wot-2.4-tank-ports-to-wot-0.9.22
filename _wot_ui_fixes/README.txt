WoT 0.9.22 UI Fixes
===================

The full WoT 0.9.22 UI Fixes, both videos included, as a pack of their own. They give the Chinese WoT 0.9.22 HD client the look of the Wargaming client:
  - the Wargaming login video and start logos (gui\flash\video\_login.usm, 254 MB, and logo_all.usm, 9 MB)
  - the 13 login backgrounds and the logo pictures of the Wargaming client, and no Chinese health announcement video at start
  - the nations in the Wargaming order in the garage filter and the tech tree (USA, Germany, USSR, UK, France, Japan, China, Czechoslovakia, Sweden; the nations a tank pack adds come after them)
  - national flags, filter icons, decals and the mark of excellence pictures without the Chinese client's censoring
  - "(c) 2009-2018 Wargaming.net. All rights reserved." under the login screen
  - the personal missions pictures of the Wargaming client: the operations page art and the reward tanks (Object 260, StuG IV, T28 Concept, T-55A), since 12 December 2026 (UI Fixes 1.1)
143 files under res_mods\0.9.22.0.1, about 320 MB installed (UI Fixes 1.1, since 12 December 2026; 1.0 had 130 files and no personal missions pictures).

It works on its own and together with every tank pack (New Nations, Handpicked 2.4, Retro Pack, Tech Tree Fillers, Tech Tree Fillers 2, Tier XI Pack, Tech Tree Filler 3, Lesta United Nations), installed before or after them. The tank packs already bring 141 of these files, all but the two videos; since 11 December 2026 they leave the videos out, so this pack is where the videos come from. Files this pack and a tank pack both bring are shared or merged by the installer, so nothing is doubled and the tank packs keep their tanks' names and nations.

Needs
-----
  WoT 0.9.22 HD. No tank pack and no offline LAN mod is needed for these files.

Install
-------
  1. Close the game and the offline launcher.
  2. Extract the archive into the game folder, so that _wot_ui_fixes sits next to WorldOfTanks.exe.
  3. Right-click _wot_ui_fixes\install_wot_ui_fixes.ps1 and choose "Run with PowerShell", or run it from a PowerShell window:
       powershell -ExecutionPolicy Bypass -File "_wot_ui_fixes\install_wot_ui_fixes.ps1"
     For a game in another folder, add -GameDir "D:\path\to\game".
  4. Start the game as usual.

  The installer is the one the tank packs use (ported_mods_engine.ps1), so it also prints its lines about the offline launcher's LAN server and the offline LAN mod. They are about ported tanks: for the UI Fixes nothing depends on them, and a warning that the LAN server or the offline LAN mod was not found can be ignored.
  The installer keeps its bookkeeping in a folder _ported_mods next to WorldOfTanks.exe, shared with the tank packs. Leave it alone; it goes away when the last pack is removed. If another mod already put one of these files there, the installer keeps a copy in _ported_mods\stock and puts it back when the pack is removed.
  Do not copy the files into res_mods by hand, above all not on top of a tank pack: a hand-copied menu.mo or tree-shared.xml would hide the pack's tanks' names and nations.

Remove
------
  Close the game, then run _wot_ui_fixes\remove_wot_ui_fixes.ps1 the same way. Every file of the pack is deleted, except those an installed tank pack also brings (all but the two videos), and the game plays its own login video and start logos again.

What else is in here
--------------------
  docstrings.txt      What the pack's files do, and what was checked.
  install_wot_ui_fixes.ps1, remove_wot_ui_fixes.ps1   Install and remove this pack.
  ported_mods_engine.ps1   The installer all the packs share (the same file in each).
  installed_files.txt The 143 files the installer puts into res_mods\0.9.22.0.1.
  server\             The module the shared installer puts into the offline launcher's LAN server for the tank packs' bots (Python 3), the same file as in the tank packs; with only this pack installed it has nothing to load.
  tools\              refresh_payload.py (Python 3), which builds payload\ from the game folder's _ui_fixes\res_mods.
  payload\            The files that get installed.
