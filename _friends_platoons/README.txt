Friends and Platoons for WoT 0.9.22
===================================

Real platoons for the offline LAN mod 1.1.4:
  - The contacts list (friends) shows every player who is online on the LAN server right now. Nobody has to add anybody.
  - "Create Platoon" opens the game's own platoon window instead of the LAN room. Invite players from the platoon window's invite button, or right-click a player in the contacts list and choose to create a platoon or invite.
  - The invited player gets a question on screen: Accept or Decline.
  - Every member selects a tank and presses Ready in the platoon window. The commander presses Battle and the whole platoon enters the same battle on the same team. There is no lobby to configure: the battle takes the settings of your last LAN room (see below).
  - In an open platoon the Battle button belongs to the commander: it is disabled for the other members, and for the commander until everybody is ready. The lamp on the platoon tab in the bottom bar turns green when everybody is ready.
  - Leaving a battle early (since 15 December 2026): platoon mates who are still fighting stay in that battle until they are destroyed or the battle ends, and only then come back to the platoon. Meanwhile the platoon window shows them "in battle" and the Battle button is disabled for everybody in the platoon, commander and members. Bot mates keep the battle going on their own after the last player has left it.
  - Platoon chat (since 15 December 2026): the chat box in the platoon window works, and in a battle the battle chat has a Platoon channel beside Team (switch to it with Tab, as in the game). Every player of the platoon reads every line, in the garage and in the battle alike, so a mate still fighting can talk to one who is back in the garage. Whoever joins later sees the last 20 lines. Bots do not write. The LAN server needs this pack, as for everything else here.
  - "Search players": the platoon window's invite button offers to fill the free seats with bot players. They are picked for the commander's tank: the same class and tier first, then one tier up or down. They fight on the commander's team with the platoon mark. When nobody else is online the seats are filled right away.
  - Battle settings (since 15 December 2026): a platoon battle uses what the commander last set in the usual LAN room (the Battle button without a platoon): the map or Random map, the battle length, the team sizes (for example 10 vs 10), the bot skill (for example Elite), the bot tier and the vehicle classes ticked for each team (RAND). The LAN room now also keeps the bot tier and the ticked classes after the game is closed, as it already kept the rest, and shows them again the next time you run the room.
  - Customize (since 16 December 2026): the platoon commander has a Customize button at the right of the platoon window, level with Leave Platoon. It opens the usual LAN room with its settings (map or Random map, battle length, team sizes, bot skill, bot tier, vehicle classes); START BATTLE in that room starts the platoon battle with them, and closing it keeps them for the next platoon battle. A commander who does not host the LAN server can change the room this way too, as long as the platoon is not entering or in a battle.
  - Ready for the commander too (since 16 December 2026): the commander presses Ready in the platoon window like everybody else, and starts the battle with the Battle! button at the top.
  - Artillery (since 16 December 2026): artillery can be taken into a platoon; every member may drive one.
  - Camouflages, paints and styles of other LAN players (since 16 December 2026): every PC now shows them on the other players' tanks. Before, the game's setting "Hide non-historical elements" (switched on in every new offline save) took them off, and every preset style of the paints pack counts as not historical. Both PCs need the same paints and camouflages (the same packs) for this.
  - LAN chat (since 16 December 2026): one chat for everybody on the LAN server, in or out of a platoon. In the garage a "LAN chat" button sits in the channel bar at the bottom right; it opens the game's own chat window. The button blinks when a line comes in while the window is closed. The last 50 lines are kept on the LAN server, so a player who joins later sees them. In a battle the lines are kept and shown when you are back in the garage. The PC that hosts the LAN server needs this pack, every player who wants to chat too.
  - It also works alone: one player, Create Platoon, invite button, Battle.
  - In a battle (since 15 December 2026): hold Ctrl and click the platoon button beside an ally's name in the team list. A bot ally joins at once, a LAN player gets the invitation and accepts it the same way, beside your name. The platoon mark shows right away and the platoon is still there in the garage after the battle.
  - Bot orders in a battle (since 15 December 2026; the T order's chat line, ground circle and minimap square were seen in the game, the driving itself was not watched to the end):
      * Press T while the crosshair is on the ground (no tank under it): the three tanks of your team nearest to you, never artillery, drive to that spot and hold there for two minutes. A green circle marks the spot for eight seconds, the map square lights up on the minimap, and the chat names the square and the tanks. A new press, or any order from the command wheel, replaces it.
      * The bots of your platoon follow the commander from the start of the battle. When they fight they stop following and come back afterwards. An order from the wheel or a T press goes first while it lasts.
      * Help (the wheel's Help! or F7): the tanks that answer follow you for two minutes, also after a fight on the way.
      * Tanks that follow you (helpers and platoon bots) shoot at the enemy you damaged last or that damaged you last (the newer of the two, for 20 seconds), as soon as they have a clear shot themselves.

Needs
-----
  WoT 0.9.22 HD with the offline LAN mod 1.1.4 (offline launcher). No tank pack is needed; it works with the stock tanks and together with every tank pack.
  The PC that runs the LAN server (the host) must have this pack installed, and every player who wants the friends list and platoons too. A player without the pack can still join the LAN room as before.

Install
-------
  1. Close the game and the offline launcher.
  2. Extract the archive into the game folder, so that _friends_platoons sits next to WorldOfTanks.exe.
  3. Right-click _friends_platoons\install_friends_platoons.ps1 and choose "Run with PowerShell", or run it from a PowerShell window:
       powershell -ExecutionPolicy Bypass -File "_friends_platoons\install_friends_platoons.ps1"
     For a game in another folder, add -GameDir "D:\path\to\game".
  4. Start the launcher and the game as usual.

  Tank packs downloaded before 14 December 2026 carry an older shared server module: if you install or update one of those after this pack, run install_friends_platoons.ps1 once more. Packs from 14 December 2026 on can be installed in any order.
  The All in One pack from 14 December 2026 on already holds this pack; the installer lets nothing be installed next to the All in One pack.
  Run the installer again after every update of the offline launcher (game and launcher closed). An update replaces the launcher's server files, and the platoon service is gone until then. The game then says so when Create Platoon is pressed and opens the usual LAN room instead.
  The installer keeps its bookkeeping in a folder _ported_mods next to WorldOfTanks.exe, shared with the tank packs. Leave it alone.

How to use
----------
  Friends list: open the contacts list in the garage. Everybody on the LAN server is listed as an online friend.
  Platoon: press Create Platoon (next to the Battle button), or right-click a friend. In the platoon window press the invite button: "Search players" fills the free seats with bots, "Invite LAN players" opens the invitation list.
  Members: choose a tank within one tier of the commander's and press Ready in the platoon window (press again to take it back). Changing the tank takes Ready away. The Battle button is disabled for members. The commander can press Ready as well.
  Commander: press Battle! (at the top) when everybody is ready; your own Ready is not needed for it. Customize (right of Leave Platoon) opens the LAN room to set the battle up; its START BATTLE starts the platoon battle. Pressing it again before the battle starts cancels. Bot mates keep their tanks; a bot mate whose tank is more than one tier away from the commander's (after the commander picked another tier, or a mate taken in a battle) gets a fitting tank while the platoon is in the garage.
  If somebody who is not in a platoon already waits in the LAN room, he runs the room and starts the battle; the platoon still stays together on one team.
  After the battle the platoon is still there, back in the garage.
  Leaving early: if you return to the garage while platoon mates still fight, a message names them, the platoon window marks them "in battle" and Battle stays disabled until the last of them is destroyed or the battle is over; then the battle results come and "Your platoon mates are back from the battle" is shown. With only bot mates left the battle runs on without you (the bots of both teams keep fighting), so it can take until the battle timer runs out. Leave Platoon ends that wait at once: the rest of the battle is then settled the way the offline mod settles every battle that nobody watches any more.

  In a battle
    Hold Ctrl (the cursor appears) and click the platoon button beside an ally in the team list on the left; this is the game's own button for platoons formed in battle.
    A bot: it becomes your platoon mate at once and keeps that seat, with its tank, for the next battles.
    A LAN player: a line in the battle chat tells him who invites him, and the accept button appears beside your name in his team list. Both PCs and the host need this pack.
    You command the platoon you form. Only the commander can invite, the platoon holds three tanks, and only tanks of your own team can join.
    A bot mate from the garage that is not in this battle gives up its seat to whoever joins in the battle.

Good to know
------------
  - With another player in the platoon, the commander presses Ready too: Battle! stays grey until everybody, the commander included, is ready (since 16 December 2026). A commander alone with bot mates does not need Ready.
  - In a platoon the LAN room (Customize, or the room after a battle) has no START BATTLE and no LEAVE button: platoon battles start with Battle! in the garage, and the window's X closes the room. While the platoon is queued, a room host inside the platoon keeps START. (Since 16 December 2026.)
  - After leaving a platoon battle early, the battle results arrive by themselves when the battle is over (the room is joined again quietly); before, they came only with the next Customize. (Since 16 December 2026.)
  - Platoon size is three. Players may take artillery; bot mates never drive artillery, so an artillery commander gets medium tanks.
  - To change what a platoon battle is played with, the commander presses Customize in the platoon window (or Battle once without a platoon), sets the LAN room as wanted and starts there or closes it; the platoon battles take those settings.
  - A saved map that the LAN server no longer has (for example a removed custom map) gives a random map. Teams smaller than the platoon are made as big as the platoon (a 1 vs 1 room gives 3 vs 3 with a full platoon). If the ticked classes cannot be filled for the commander's tank, that one battle picks the classes at random and says so; the room keeps your ticks.
  - Tried in the game on 16 December 2026 with a stand-in second player and with two bot mates: Battle! grey until the commander was ready too, no START BATTLE / LEAVE in the Customize room, and after leaving a battle early the result notification came by itself when the battle was over.
  - The battle settings were checked with the pack's tests and in the game on 15 December 2026: a LAN room set to 10 vs 10, Elite bots, Same tier on Elustametat gave two platoon battles with two bot mates (one after restarting the game) with exactly that: 10 vs 10, Elite, all tanks the tier of the commander's, on Elustametat.
  - Bot mates follow the commander; when they fight they stop following and come back afterwards.
  - A room whose line-up was fixed in the launcher keeps that line-up, and bot mates stay out of that battle.
  - A tank picked in the garage between battles now reaches the LAN room by itself, and a platoon start waits a moment until the room has every member's new tank (fixed 15 December 2026). Before, the next battle of a player who stayed in the room and changed tank ended at once in the garage, and the error report said "the mounted vehicle descriptor does not match". Checked with the pack's tests, not yet in a game between two PCs.
  - Customize, the commander's Ready, artillery in platoons, the other players' camouflages and the LAN chat were made on 16 December 2026 and checked with the pack's tests only; they were not yet seen in the game or between two PCs.
  - Private chat with one friend, friend groups and notes are not part of this; the list is only there to see and invite players. For talking to everybody there is the LAN chat.
  - The in-battle invitation was tried in the game on 15 December 2026 with a bot: with Ctrl held the button shows beside the ally in the wide team list, one click and the game says "Platoon 1 created" and "<name> joined the platoon", both rows get the platoon mark, and after the battle the platoon window in the garage holds the bot with its tank. Inviting a second human was not tried.
  - Tried in the game on 14 December 2026 with one player and two bot mates (platoon window, start, one team, platoon marks, the platoon after the battle). Inviting a second player and a LAN game between two PCs were not tried yet.

Remove
------
  Close the game and the launcher, then run _friends_platoons\remove_friends_platoons.ps1 the same way. Create Platoon opens the LAN room again.

What else is in here
--------------------
  docstrings.txt      What the add-on and the tools do, and what was checked.
  install_friends_platoons.ps1, remove_friends_platoons.ps1   Install and remove this pack.
  ported_mods_engine.ps1   The installer all the packs share, here with the step that copies server extensions.
  installed_files.txt The files the installer puts into res_mods\0.9.22.0.1.
  addon\              The sources of the two game add-ons (Python 2.7): platoons, contacts and chats, and the other LAN players' camouflages.
  server\             ported_bot_plans.py, the packs' shared server module, here able to load extensions, and ported_ext_friends_platoons.py, the platoon service for the LAN server (Python 3); server\docstrings.txt describes both.
  tools\              refresh_payload.py builds payload\, squad_window.py the platoon window with the Customize button; test_server.py, test_client.py, test_global_chat.py, test_lan_exteriors.py and room_server.py are the checks.
  payload\            The files that get installed.
  build\              Test logs and the two diffs of the shared files against the other packs' copies. Kept with the sources, not in the download.
