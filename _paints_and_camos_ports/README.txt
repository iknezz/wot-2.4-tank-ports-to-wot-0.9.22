WOT All Paints and Camos Ports to WOT 0.9.22
============================================

The paints, camouflages and preset styles the WoT 2.4 client and the Lesta client (Mir Tankov) show their players, brought to the Exterior screen of WoT 0.9.22 HD with the offline LAN mod (org.colorfulmeans.offline_lan_0922 1.1.4). They can be bought and put on the stock tanks and on the tanks of every tank pack.

What it adds
------------
  Paints:         157 in the Paints tab  (156 from the 2.4 client, 1 from the Lesta client)
  Camouflages:    555 in the Camouflages tab  (541 from the 2.4 client, 14 from the Lesta client)
  Preset styles:  321 in the Styles tab  (241 from the 2.4 client, 80 from the Lesta client)
  Besides these the pack holds 91 paints and 147 camouflages that no tab lists: the clients hide them from their own Exterior screen, but styles taken here are made of them.
  With no tank pack installed the game shows 317 of the styles; 3 are for Italian tanks and 1 for the Lesta United Nations tanks, and so are 8 paints and 23 camouflages (shown and unseen together). They appear once a pack with that nation is installed.
  860 files under res_mods\0.9.22.0.1, about 285 MB installed (282 camouflage textures, 248 paint pictures, 321 style pictures, 8 lists, 1 add-on).

  Since 15 December 2026 the pack is much smaller than its first build (1,005 paints, 2,091 camouflages, no styles). Gone are the items the source clients never show in their Exterior screen (tag hiddenInUI) and the camouflages 0.9.22 drew as black boxes (see below). A save that has one of the removed items on a tank: take it off before installing this build, or the tank shows without it.

  Prices: a paint costs 20 gold a part, a camouflage 50 gold a part, a style 750 gold, the prices 0.9.22 has for its own (the groups "custom paint", "legacy camo" and "style gold"). What you buy stays in the save, as with the game's own items.
  Where: garage, Exterior. The paints are under Paints, the camouflages under Camouflages, the styles under Styles; the paint and camouflage group names end in "(2.4)" or "(Lesta)".
  Styles: a style puts its camouflage and paint on the whole tank in one step, for every season. A style of the newer clients also carries emblems, inscriptions, projection decals and gun marks of its own; 0.9.22 has none of these items, so here a style is its camouflage and its paint (271 outfits lose decals, 44 projection decals, 18 insignias). The ageing effect of a style is kept where 0.9.22 has the same effect.
  Who can wear them: every tank, except where the source client ties an item to one nation or to some tiers (most national camouflages; a few paints for tier VIII and up). Items the 2.x clients tie to single tanks are open to all tanks here.
  Seasons: the old seasonal camouflages fit their season only (summer, winter, desert), the newer ones fit all three, as in the source clients.
  Names: English. The Lesta items have Russian names only; they were translated for this pack (tools\lesta_names.json). A few items have no name in either client and show their file name.

What is left out, and why
-------------------------
  Black boxes: the 2.x clients have "full colour" camouflages whose texture holds the finished picture. 0.9.22 mixes four palette colours by the texture's channels instead, and such a pattern comes out black, in the list and on the tank. The build draws every pattern the way 0.9.22 does and leaves out the ones that come out black: 855 of the 2.4 client, 815 of the Lesta client. One full colour pattern is taken all the same, redrawn in four colours (Watermelon Combined Arms, see below).
  Hidden items: paints and camouflages the clients mark hiddenInUI (parts of styles, event and technical items) are not listed. 333 + 424 paints and 69 + 64 camouflages of that kind are not in the pack at all; 91 paints and 147 camouflages are in it unseen, because a style taken here uses them.
  Paints, 2.4 client (757 in its list): 83 more are paints 0.9.22 already sells, 149 look exactly like another one taken.
  Paints, Lesta client (997): 435 are the same paints as in the 2.4 client or as each other, 82 are in 0.9.22 already.
  Camouflages, 2.4 client (1,696): 135 more are in 0.9.22 or in a tank pack already, 21 look exactly like another one taken, 1 has no picture in the client.
  Camouflages, Lesta client (1,770): 630 more are the same as in the 2.4 client or as each other, 139 are in 0.9.22 or a tank pack already, 31 are painted onto one tank's own texture layout, 2 are a glow layer with no pattern under it, 1 uses a tank's skin as its picture, 1 has no picture.
  Styles, 2.4 client (1,449): 317 are 3D styles (they swap the tank's model), 647 use a full colour camouflage, 126 are hidden in the client, 11 are rentals, 54 have no picture, 53 are in 0.9.22 or a tank pack already.
  Styles, Lesta client (1,449): 251 are 3D styles, 599 use a full colour camouflage, 185 are hidden, 13 are rentals, 54 have no picture, 267 are the same styles as in the 2.4 client or already in the game.
  Decals, inscriptions, emblems, 3D styles, projection decals and attachments are not part of this pack.

What looks different from the newer clients
-------------------------------------------
  0.9.22 draws a camouflage as one tiled pattern with four colours. What the 2.x clients add on top is not drawn: the pattern's rotation (272 camouflages have one, they show unrotated), the gloss and metal maps (21), gloss and metal values (33 and 30), relief maps (9) and glow maps (2). The pattern and its colours are the source's own.
  The picture of a paint in the list is drawn for this pack: the game's paint can in the paint's colour.
  Watermelon Combined Arms (added 16 December 2026; the Lesta style "Bakhchevyy obshchevoyskovoy", melons for all tanks): in the Lesta client its camouflage is a full colour painting, which 0.9.22 cannot draw. For this pack the painting was redrawn in the four colours 0.9.22 mixes: very dark (the gaps and the seeds), dark green, red and light green, each texel one of the four. So the style shows flat-coloured watermelon slices, whole melons and leaves, like a print with four inks; the white rind, the shading inside a colour and the seeds' shine of the original are gone. Its olive paint (70 79 51) goes on the parts the camouflage does not cover, as in the Lesta client. 750 gold, for every tank except the five the Lesta client leaves out too (Ch01_Type59_Gold, G114_Rheinmetall_Skorpian, G119_Panzer58_BF, A13_T34_hvy_BF, R61_Object252_BF). Not yet seen in the game.
  The pack was checked with the game's own loading code outside the game (see docstrings.txt). In the game (14 December 2026) both tabs of the Exterior screen listed the new items, two camouflages were put on a tank, bought and were still there after a restart. Only those few were looked at on a tank; the other items were not.
  The build of 15 December 2026 (black boxes and hidden items out, styles in) passed the same checks outside the game. In the game (15 December 2026, T-72A): the Camouflages tab showed no black box in the four stretches of the list looked at, the Preset Styles list showed the new styles with their pictures at 750 gold, and "Striker: type 2" drew on the whole tank in the preview. Nothing was bought; the rest of the lists was not gone through.

Needs
-----
  WoT 0.9.22 HD with the offline LAN mod 1.1.4. No tank pack is needed.
  It works together with every single tank pack (New Nations, Handpicked 2.4, Retro Pack, Tech Tree Fillers 1 to 3, Tier XI, Tier XII, WoT HEAT, Lesta Tech Tree Filler, Lesta United Nations) and with the UI Fixes pack, installed before or after them: it replaces none of the game's or the packs' lists, its items are added when the game starts.
  Not beside the All in One pack: the shared installer lets nothing be installed next to it. The All in One pack of 14 December 2026 holds the first build of this pack (with the black boxes, without the styles) until it is rebuilt.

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
  First take the pack's paints, camouflages and styles off your tanks in the Exterior screen (a save that still has one on a tank names an item the game no longer knows). Then close the game and run _paints_and_camos_ports\remove_paints_and_camos_ports.ps1 the same way. Every file of the pack is deleted; files an installed tank pack also brings (2 Italian camouflage pictures) stay.

Offline mod 1.1.4
-----------------
  This build is for offline LAN mod 1.1.4. The offline mod gives every item of the Exterior screen its price when the garage first opens, and stops with an error on an item it has no price for; the pack's items use the mod's own price groups and are added before that moment.
  After every update of the offline launcher, run the installer of one installed pack again, with the game and the launcher closed (needed by the tank packs; this pack's own files are not touched by an update).
  In a save made before the pack was installed the new items have to be bought (20 or 50 gold a part, 750 gold a style).

What else is in here
--------------------
  docstrings.txt      What the pack's files do, why, and what was checked.
  PORTING_STEPS.txt   How the pack is built from the two clients.
  install_paints_and_camos_ports.ps1, remove_paints_and_camos_ports.ps1   Install and remove this pack.
  ported_mods_engine.ps1   The installer all the packs share (the same file in each).
  installed_files.txt The 860 files the installer puts into res_mods\0.9.22.0.1.
  server\             The module the shared installer puts into the offline launcher's LAN server for the tank packs' bots (Python 3), the same file as in the tank packs. This pack changes nothing about bots.
  addon\              The source of the add-on that adds the items when the game starts (Python 2.7), with its docstrings.txt.
  tools\              The build and check tools (Python 3; the checks in tools\loadtest run with Python 2.7), with their docstrings.txt.
  payload\            The files that get installed.
