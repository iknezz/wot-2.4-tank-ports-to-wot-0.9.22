WOT All Paints and Camos Ports to WOT 0.9.22
============================================

Every paint and every camouflage of the WoT 2.4 client and of the Lesta client (Mir Tankov), brought to the Exterior screen of WoT 0.9.22 HD with the offline LAN mod (org.colorfulmeans.offline_lan_0922 1.1.4). They can be bought and put on the stock tanks and on the tanks of every tank pack.

What it adds
------------
  Paints:        1,005  (525 from the 2.4 client, 480 from the Lesta client)
  Camouflages:   2,091  (1,511 from the 2.4 client, 580 from the Lesta client)
  With no tank pack installed the game shows 997 paints and 2,064 camouflages; 8 paints and 21 camouflages are for Italian tanks and 6 camouflages for the Lesta United Nations tanks, and they appear once a pack with that nation is installed (New Nations / Tech Tree Ports for Italy, Lesta United Nations for that nation).
  The game itself has 93 paints and 338 camouflages; with this pack that is 1,090 paints and 2,402 camouflages, and 1,098 and 2,447 with all the tank packs.
  2,645 files under res_mods\0.9.22.0.1, about 1.67 GB installed (1,634 camouflage textures, 1,005 paint pictures, 5 lists, 1 add-on).

  Prices: a paint costs 20 gold a part, a camouflage 50 gold a part, the prices 0.9.22 has for its own (the groups "custom paint" and "legacy camo"). What you buy stays in the save, as with the game's own items.
  Where: garage, Exterior. The paints are under Paints, the camouflages under Camouflages; the group names end in "(2.4)" or "(Lesta)".
  Who can wear them: every tank, except where the source client ties an item to one nation or to some tiers (most national camouflages; a few paints for tier VIII and up). Items the 2.x clients tie to single tanks are open to all tanks here.
  Seasons: the old seasonal camouflages fit their season only (summer, winter, desert), the newer ones fit all three, as in the source clients.
  Names: English. The Lesta items have Russian names only; they were translated for this pack (tools\lesta_names.json). A few items have no name in either client and show their file name.

What is left out, and why
-------------------------
  Paints, 2.4 client (757 in its list): 83 are paints 0.9.22 already sells, 149 look exactly like another one taken (same colour, gloss and metal value).
  Paints, Lesta client (997): 435 are the same paints as in the 2.4 client or as each other, 82 are in 0.9.22 already.
  Camouflages, 2.4 client (1,696): 135 are in 0.9.22 or in a tank pack already, 49 look exactly like another one taken (same picture, season and colours), 1 has no picture in the client.
  Camouflages, Lesta client (1,770): 1,016 are the same as in the 2.4 client or as each other, 139 are in 0.9.22 or a tank pack already, 31 are painted onto one tank's own texture layout (0.9.22 can only tile a pattern), 2 are a glow layer with no pattern under it, 1 uses a tank's skin as its picture, 1 has no picture.
  Decals, inscriptions, emblems, 2D and 3D styles, projection decals and attachments are not part of this pack.

What looks different from the newer clients
-------------------------------------------
  0.9.22 draws a camouflage as one tiled pattern with four colours. What the 2.x clients add on top is not drawn: the pattern's rotation (1,460 camouflages have one, they show unrotated), the gloss and metal maps (326), gloss and metal values (82 and 65), relief maps (49) and glow maps (23). The pattern and its colours are the source's own.
  The picture of a paint in the list is drawn for this pack: the game's paint can in the paint's colour.
  The pack was checked with the game's own loading code outside the game (see docstrings.txt). In the game (14 December 2026) both tabs of the Exterior screen listed the new items, two camouflages were put on a tank, bought and were still there after a restart. Only those few were looked at on a tank; the other items were not.

Needs
-----
  WoT 0.9.22 HD with the offline LAN mod 1.1.4. No tank pack is needed.
  It works together with every single tank pack (New Nations, Handpicked 2.4, Retro Pack, Tech Tree Fillers 1 to 3, Tier XI, Tier XII, WoT HEAT, Lesta Tech Tree Filler, Lesta United Nations) and with the UI Fixes pack, installed before or after them: it replaces none of the game's or the packs' lists, its items are added when the game starts.
  Not beside the All in One pack: the shared installer lets nothing be installed next to it. The All in One pack from 14 December 2026 on already holds these paints and camouflages.

Install
-------
  1. Close the game and the offline launcher.
  2. Extract the archive into the game folder, so that _paints_and_camos_ports sits next to WorldOfTanks.exe.
  3. Right-click _paints_and_camos_ports\install_paints_and_camos_ports.ps1 and choose "Run with PowerShell", or run it from a PowerShell window:
       powershell -ExecutionPolicy Bypass -File "_paints_and_camos_ports\install_paints_and_camos_ports.ps1"
     For a game in another folder, add -GameDir "D:\path\to\game".
  4. Start the game through the offline launcher as usual.

  The installer is the one the tank packs use (ported_mods_engine.ps1). It keeps its bookkeeping in a folder _ported_mods next to WorldOfTanks.exe, shared with the tank packs. Leave it alone; it goes away when the last pack is removed.
  Do not copy the files into res_mods by hand.

Remove
------
  First take the pack's paints and camouflages off your tanks in the Exterior screen (a save that still has one on a tank names an item the game no longer knows). Then close the game and run _paints_and_camos_ports\remove_paints_and_camos_ports.ps1 the same way. Every file of the pack is deleted; files an installed tank pack also brings (2 Italian camouflage pictures) stay.

Offline mod 1.1.4
-----------------
  This build is for offline LAN mod 1.1.4. The offline mod gives every item of the Exterior screen its price when the garage first opens, and stops with an error on an item it has no price for; the pack's items use the mod's own price groups and are added before that moment.
  After every update of the offline launcher, run the installer of one installed pack again, with the game and the launcher closed (needed by the tank packs; this pack's own files are not touched by an update).
  In a save made before the pack was installed the new items have to be bought (20 or 50 gold a part).

What else is in here
--------------------
  docstrings.txt      What the pack's files do, why, and what was checked.
  PORTING_STEPS.txt   How the pack is built from the two clients.
  install_paints_and_camos_ports.ps1, remove_paints_and_camos_ports.ps1   Install and remove this pack.
  ported_mods_engine.ps1   The installer all the packs share (the same file in each).
  installed_files.txt The 2,645 files the installer puts into res_mods\0.9.22.0.1.
  server\             The module the shared installer puts into the offline launcher's LAN server for the tank packs' bots (Python 3), the same file as in the tank packs. This pack changes nothing about bots.
  addon\              The source of the add-on that adds the items when the game starts (Python 2.7), with its docstrings.txt.
  tools\              The build and check tools (Python 3; the checks in tools\loadtest run with Python 2.7), with their docstrings.txt.
  payload\            The files that get installed.
