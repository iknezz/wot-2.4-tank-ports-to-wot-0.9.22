WOT 0.9.1 Retro Ports to WoT 0.9.22
===================================

Four tanks as they were in World of Tanks 0.9.1 (EU client 0.09.01.00.00), taken from that client and converted for WoT 0.9.22 HD with the offline LAN mod (org.colorfulmeans.offline_lan_0922 1.1.4): the Waffenträger auf E-100, the FV215b (183) "Deathstar", the FV4202 and the AMX 50 Foch (155), with their 0.9.1 models, armour, guns and values.

0.9.22 still has these four tanks in its files, with the values later patches gave them, but no one can buy them there. The ported tanks are new vehicles next to them, named "... Restored" (the 183 is the "Deathstar"), so no stock tank changes. They are tech tree tanks: researched with XP and bought for credits, not premiums.

This bundle works on its own, and together with "WOT 2.4 Tank Ports to WOT 0.9.22" (folder _tank_ports) and "WOT 2.4 Tech Tree Ports to WOT 0.9.22" (folder _techtree_ports), installed in any order (see "With the other bundles" below).

Tanks in this bundle
--------------------
  G98_Waffentrager_E100_Restored   Waffenträger auf E-100 Restored, Germany, tier X tank destroyer
                Research: 205,000 XP, from the Waffenträger auf Pz. IV's 15 cm Pak L/38 (second turret), the gun that also leads to the Grille 15.
                Shop: 6,100,000 credits. Sells for 3,050,000 credits.
                Modules: chassis 82,500, guns 12,8 cm Kanone L/61 339,000 and 15 cm Pak L/38 340,000, engine Maybach Neues Projekt 135,000, radio 10WSc 51,600 credits.
                Shells: 12,8 cm: AP 1,260 credits, APCR 11 gold, HE 1,055 credits. 15 cm: AP 1,260 credits, HEAT 15 gold, HE 1,120 credits.
                The 15 cm gun keeps its 0.9.1 penetration (AP 235 mm, 246 mm on 0.9.22's own gun), so the bundle brings a copy of that gun for this tank.

  GB48_FV215b_183_Restored   FV215b (183) Deathstar, UK, tier X tank destroyer
                Research: 235,000 XP, from the Tortoise's 120 mm AT Gun L1A1, the gun that also leads to the FV217 Badger.
                Shop: 6,100,000 credits. Sells for 3,050,000 credits.
                Modules: chassis 82,500, turret 66,000, gun 183 mm L4 335,000, engine Rolls-Royce Meteor Mk. 12 50,000, radio SR C45 45,600 credits.
                Shells: AP 2,250 credits, HESH 20 gold, HE 1,900 credits.
                The HESH shell keeps its 0.9.1 penetration (275 mm, 230 mm in 0.9.22), so the bundle brings a copy of the gun for this tank.

  GB70_FV4202_105_Restored   FV4202 Restored, UK, tier X medium tank
                Research: 180,000 XP, from the Centurion Mk. 7/1's 105 mm Royal Ordnance L7A1 (second turret), the gun that also leads to the Centurion Action X.
                Shop: 6,100,000 credits. Sells for 3,050,000 credits.
                Modules: chassis 82,500, turret 66,000, gun 105 mm Royal Ordnance L7A1 290,000, engine Rolls-Royce Meteor M120A 50,000, radio SR C45 45,600 credits.
                Shells: APDS 1,200 credits, HESH 13 gold, HESH 950 credits.
                Its engine, the Rolls-Royce Meteor M120A, is not in 0.9.22; it comes from 0.9.1 with the sound of a Meteor engine 0.9.22 has.

  F64_AMX_50Fosh_155_Restored   AMX 50 Foch (155) Restored, France, tier X tank destroyer
                Research: 290,000 XP, from the AMX 50 Foch's 120 mm SA46, the gun that also leads to the AMX 50 Foch B.
                Shop: 6,100,000 credits. Sells for 3,050,000 credits.
                Modules: chassis 82,500, gun 155 mm AC SA58 375,000, engine Saurer 99,800, radio SCR 619 54,000 credits.
                Shells: AP 1,560 credits, HEAT 17 gold, HE 1,090 credits.

  For all four: the models, armour and values are those of 0.9.1. Sounds and effects come from 0.9.22 (from the stock version of the same tank and from its guns and engines there), since 0.9.22 cannot play the 0.9.1 sound files. Textures: the 0.9.22 versions of these tanks are remodelled, so their textures were projected onto the 0.9.1 models wherever the shapes match (most of each tank; the HD _hd textures too), and the rest keeps its 0.9.1 texture, converted and toned to the same paint (the FV215b 183's whole turret does, since 0.9.22's turret is a different shape). Paint and camouflage from the Exterior screen work on them, with the camouflage pattern as big as on the stock 0.9.22 tank; where a tank keeps its 0.9.1 texture, camouflage stays off the same parts as in 0.9.1.

Where they are in the tech tree
-------------------------------
  Germany: the WT E-100 Restored sits right of the Waffenträger auf Pz. IV, directly above the Grille 15; both come from the Pz. IV WT's 15 cm gun. To make room the Grille 15 and the Jagdpanzer E 100 under it moved one row down each; their lines still come from the same tanks.
  UK: the FV4202 Restored sits above the Centurion Action X, both after the Centurion Mk. 7/1's 105 mm gun. The FV215b (183) Deathstar sits under the FV217 Badger, both after the Tortoise's 120 mm gun.
  France: the AMX 50 Foch (155) Restored sits under the AMX 50 Foch B, both after the AMX 50 Foch's 120 mm gun.
  The places are set in tools\tree_layout.json (row and column per tank, explained in tools\docstrings.txt). To move a tank, change it there, run tools\refresh_payload.py and install again.

Needs
-----
  WoT 0.9.22 HD with the offline LAN mod 1.1.4 in mods\0.9.22.0.1.
  Without that mod the tanks still load, but they have no price and get no styles.

Install
-------
  1. Close the game and the offline launcher.
  2. Extract the archive into the game folder, so that _retro_ports sits next to WorldOfTanks.exe.
  3. Right-click _retro_ports\install_retro_ports.ps1 and choose "Run with PowerShell", or run it from a PowerShell window:
       powershell -ExecutionPolicy Bypass -File "_retro_ports\install_retro_ports.ps1"
     For a game in another folder, add -GameDir "D:\path\to\game".
     It ends by naming the LAN server it set up for bots ("The LAN server in ... loads the bot rows of ported tanks"). If it says instead that it did not find the LAN server, start the offline launcher once, close it, and run the installer again.
  4. Start the game through the offline launcher as usual.

  The installer keeps its bookkeeping in a folder _ported_mods next to WorldOfTanks.exe. Leave it alone; it goes away when the last bundle is removed.
  If another mod already put a file the bundle needs there (for example its own uk list.xml), the installer keeps a copy in _ported_mods\stock and puts it back when the bundle is removed. The two mods still cannot both be active for that file: the bundle's copy is the one in use while it is installed.

Remove
------
  Close the game, then run _retro_ports\remove_retro_ports.ps1 the same way. Every file the bundle installed is deleted (or goes back to what the other installed bundles bring), files of other mods are put back, and the Waffenträger auf Pz. IV, Tortoise, Centurion Mk. 7/1 and AMX 50 Foch lead to their stock tanks only again. Saves need no change: the offline mod drops vehicles the game no longer knows.

With the other bundles
----------------------
  All three bundles use the same installer, ported_mods_engine.ps1 (the same file in each). A file several bundles bring the same is put there once; a file each changes in its own way (the British and French list.xml, components and texts, the tech tree layouts, the battle icon atlases) is merged so it holds the tanks of all of them. With _tank_ports installed, the British and French trees show the tanks of both: the Victorious, Gryphon, Belier and Durendal keep their places, and so do the restored tanks. Install and remove the bundles in any order; the others stay complete.
  This bundle's ported_mods_engine.ps1 is newer than the one in the earlier archives of the other two bundles (a merged tree node now keeps its own row). The installer that runs is the one of the bundle you install or remove, so if you have _tank_ports or _techtree_ports from an older archive, copy this ported_mods_engine.ps1 over theirs (it is the same file for all three).

In the game
-----------
  Research and shop: in an unlocked (sandbox) save the four tanks and their modules count as researched, like the stock tanks there, and the Store sells them for 6,100,000 credits each. In a career save they are researched like any tech tree tank: research the predecessor's gun, then the tank with the XP above, then buy it.
  Selling: for half its price, 3,050,000 credits.
  Battles: you can take them into battle, and bots can drive them too. Each tank's registry carries bot rows copied from a stock tank of the same class and tier (the Grille 15 for the WT E-100, the stock 183 and Foch 155 for those two, the Centurion Action X for the FV4202), and an interior map for module and crew damage, taken from the stock version of the same tank and fitted to the restored one (the WT E-100's map has the T30's surveying device and the Foch 155's the 183's turret rotator, which their stock maps lack). On a LAN, every player needs this bundle installed.
  Not tried in the game yet: the bundle passed the offline load tests (every tank and texture loads, alone and with the other bundles), but the game has not been started with it, so check the tanks in the garage and in a battle before relying on them.
  Fixed 2026-12-10: a battle with the FV4202 or the FV215b (183) Restored did not start (0.9.1 tanks have no ambient occlusion decals under the hull, and 0.9.22 needs one to build the tank in battle). All four tanks now carry their stock twin's, fitted to their size. A battle with the FV4202 Restored was seen working the same day; the other three not yet tried in battle.

WoT 0.9.22 UI Fixes
-------------------
Since 10 December 2026 every one of the four packs (Handpicked 2.4, New Nations, Retro Pack, Tier XI) also installs the WoT 0.9.22 UI Fixes, which give the Chinese 0.9.22 client the Wargaming look:
  - the 13 login backgrounds and the logo pictures of the Wargaming client, and no Chinese health announcement video at start
  - the nations in the Wargaming order in the garage filter and the tech tree (USA, Germany, USSR, UK, France, Japan, China, Czechoslovakia, Sweden, then Poland and Italy)
  - national flags, filter icons, decals and the mark of excellence pictures without the Chinese client's censoring
  - "(c) 2009-2018 Wargaming.net. All rights reserved." under the login screen
  - the personal missions pictures of the Wargaming client: the operations page art and the reward tanks (Object 260, StuG IV, T28 Concept, T-55A), since 12 December 2026 (UI Fixes 1.1)
They are installed and removed with the pack like its other files; with several packs installed they are shared, so nothing is doubled. Do not install the UI Fixes zip by hand on top of a pack: the pack already has its files, merged with the pack's own texts and nation list (a hand-copied menu.mo or tree-shared.xml would hide the pack's tanks' names and nations).
No pack carries the two UI Fixes videos, the login video and the start logos (gui\flash\video\_login.usm and logo_all.usm, about 263 MB), since 11 December 2026: the game plays its own login video and start logos (res\gui\flash\video) instead, and every archive is about 260 MB smaller. A game that got them from an earlier version of a pack keeps them until the last pack that still lists them is installed again or removed. The full UI Fixes, both videos included, are a pack of their own, "WoT 0.9.22 UI Fixes" (folder _wot_ui_fixes): it installs with the same installer, alone or next to any pack, and keeps the videos whatever happens to the tank packs.

What else is in here
--------------------
  PORTING_STEPS.txt   How these tanks were ported, step by step: to build them again or to port another 0.9.1 tank.
  docstrings.txt      What the bundle's files and the installer do, line by line.
  install_retro_ports.ps1, remove_retro_ports.ps1   Install and remove this bundle.
  ported_mods_engine.ps1   The installer all three bundles share.
  addon\              Source of the add-on (Python 2.7), the same as in the other bundles.
  ui_fixes\           Source of the two interface fixes (Python 2.7), the same as in the other bundles and _ui_fixes.
  ui_fixes\res_mods_skip.txt   The UI Fixes files this pack leaves out (the two videos).
  ui_fixes\res_mods_files.txt  The 141 files of the WoT 0.9.22 UI Fixes this pack's payload carries (all but the two videos), and how each got there (copied, or merged with the pack's own .mo texts or nation list). tools\ui_fix_files.py puts them there from the game folder's _ui_fixes\res_mods.
  server\             The hook module the installer puts into the offline launcher's LAN server (Python 3).
  tools\              The converters and helpers used for the port (Python 3), with tools\docstrings.txt, and tools\loadtest (Python 2.7), which checks without starting the game that it can read every tank.
  tanks\              One file list per tank.
  payload\            The files that get installed.

Offline mod 1.1.4 (since 14 December 2026)
------------------------------------------
This build is for offline LAN mod 1.1.4. That version's LAN server takes every tank's tier from its own list of stock tanks and refuses a tank that is not on it, so a download from before 14 December 2026 cannot start a battle in a ported tank under 1.1.4. The installer now also gives the server the tiers of the ported tanks (tier XI and XII count as tier X there, as before), and the add-on follows the other 1.1.4 changes (bot line-up rules, research, interior layouts).
After every update of the offline launcher, run the installer of one installed pack again, with the game and the launcher closed: an update replaces the launcher's server files, and the installer's lines in them are gone. Until then the server refuses ported tanks.
Tested with 1.1.4 on 14 December 2026 (two battles). The files are written to keep working with 1.1.3, but that was not tried again.
