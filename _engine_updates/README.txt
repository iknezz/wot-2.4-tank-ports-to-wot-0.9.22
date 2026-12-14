Engine Updates for WoT 0.9.22 offline battles
=============================================

Performance tweaks for the offline LAN mod 1.1.4 (wot-0.9.22-offline-battles 1.1.4), for offline and LAN battles. It changes no game rule, no tank and no setting of yours; it only takes measuring overhead out of the mod's battle code, and offers three more switches that are off until you turn them on.

Why
---
In a 15v15 battle the offline mod runs a second, hidden game (the "worker") that drives all 29 bots. In our logs that hidden game is the slow part, not your own screen:
  - your game: about 90 frames a second on average, 68 in the worst half minute
  - the hidden bot game: 27 frames a second on average and 8 in the worst half minute; one round of bot control takes about 111 ms where the mod wants one every 100 ms
  - so bots react late: a firing lane waits 0.3 to 0.6 s in a queue (over 1 s at worst), and a bot's shot shows about 0.2 s late
The work inside a round of bot control is spread over dozens of small steps, most of it collision against the map, and the mod's author has already tuned it. There is no single slow piece to fix from outside. What this pack can remove safely is the mod's own time measuring, which runs on every one of those steps.

What it does
------------
On after install:
  1. Diagnostic fast paths (both games). 119 of the mod's functions are wrapped in timers and about 330 places count events for the mod's error reports. The pack lets those functions run directly and stops the hidden game's 30-second timing captures. Measured outside the game: 1.6 ms less per round of bot control normally and about 7 ms less while a capture ran, of 111 ms.
  2. Fast engine rays (both games). The mod asks the game engine for about 880 collision rays per round of bot control; the Python around each ray goes from 1.25 to 0.47 millionths of a second. Measured outside the game: 0.7 ms less per round. Results are identical (97,040 test rays compared).
Together: about 2% less work per round of bot control, about 7% while the mod was capturing. Expect a slightly steadier bot game, not a different one. This is honest small change: it has not been measured in a battle yet.

Also on after install, and not about speed:
  Garage slot fix. A tank you win for good in a mission or in the campaign now brings a garage slot of its own instead of using up one of yours. Campaign tanks already in the garage get their slot on the next load; mission prize tanks you already own cannot be told apart from bought ones, so they get none afterwards. It is the same file the tank packs bring from 14 December 2026 on (mod_offline_lan_0922_reward_slots.pyc), so it does not matter which pack installs it.

Off until you turn them on (they are trade-offs):
  3. far_bot_planning. Bots further than 150 m from every living player rethink their plan every 0.30 s instead of 0.15 s, beyond 350 m every 0.60 s. They still drive, aim and shoot every round. "overload" does this only while the bot game cannot keep up, "always" all the time. This is the mod author's own unused throttle; estimated 6 to 10% less work per round. When you are dead or watching, every bot plans at the full rate.
  4. shot_lane_pairs. How many bot-to-target firing lanes the bot game checks per round; the mod's value is 16. 24 or 32 shortens the wait before a bot may fire, and makes every round a little longer (about 0.2 ms per lane).
  5. worker_priority. Runs the hidden bot game above normal priority in Windows. Only useful when other programs take CPU time from it.

Switches
--------
One file: res_mods\0.9.22.0.1\scripts\client\gui\mods\engine_updates.json (the copy the installer puts there; edit it with Notepad, with the game closed).
    "diagnostic_fast_paths": true        true or false
    "engine_query_fast_ray": true        true or false (needs diagnostic_fast_paths)
    "far_bot_planning": "off"            "off", "overload" or "always"
    "shot_lane_pairs": 16                16 to 64
    "worker_priority": false             true or false
A wrong value or a broken file means the shipped value for that line. Running the installer again puts the shipped file back.
Each game writes what is active into its log in the game folder, in lines that start with [Engine Updates]: offline-player-python.log for your game and offline-worker-python.log for the hidden bot game.
The pack switches itself off where it does not know the code: with another version of the offline mod it says "not active: this offline mod version has other ... code" and the mod runs as it came. When the launcher is started with START_DIAGNOSTIC_TEST.bat or START_SPIKE_PROFILE.bat it also stays out of the way, so error reports are complete.
Note: with diagnostic fast paths on, the hidden game no longer writes its "PERF combat_..." lines. If the mod's author asks you for such a report, set "diagnostic_fast_paths": false for that battle.

Measuring it yourself
---------------------
  tools\perf_report.py (Python 3) reads the mod's performance lines:
       py tools\perf_report.py "<game>\offline-worker-python.log"
       py tools\perf_report.py before\offline-worker-python.log after\offline-worker-python.log
  Play one battle without the pack, copy offline-worker-python.log and offline-player-python.log away (they are rewritten at every start), play the same map and tank with the pack, and compare. The lines to watch: "stage bots_update ms per frame", "frames per second, worst 30 s window" and "share of frames with capped simulation time" of the bot simulation, and "bot shot echo wait ms".
  build\baseline_worker_2026-12-14.txt and build\baseline_player_2026-12-14.txt are our four battles without the pack. Kept with the sources, not in the download.

Other things that cost time (not changed by this pack, they are your settings)
  - The mod's "last battle" recording: about half a millisecond per frame in your game.
  - Graphics settings count twice, because the hidden bot game uses them too. Lower shadows help both games.

Needs
-----
  WoT 0.9.22 with the offline LAN mod 1.1.4. Works with or without the tank packs, installed before or after them.
  Re-run the installer after every launcher update, like the other packs. After an update of the offline mod itself the pack may report "not active" until it is updated: that is the safety check, nothing is broken.

Install
-------
  1. Close the game and the offline launcher.
  2. Put the folder _engine_updates into the game folder, next to WorldOfTanks.exe.
  3. Right-click _engine_updates\install_engine_updates.ps1 and choose "Run with PowerShell", or run it from a PowerShell window:
       powershell -ExecutionPolicy Bypass -File "_engine_updates\install_engine_updates.ps1"
     For a game in another folder, add -GameDir "D:\path\to\game".
  4. Start the game as usual.

  The installer is the one the tank packs use (ported_mods_engine.ps1), so it also prints its lines about the offline launcher's LAN server and ported tanks. For this pack nothing depends on them.
  The All in One pack from 14 December 2026 on already holds this pack; the installer lets nothing be installed next to it. Beside an older All in One pack, copy the three files of payload\res_mods\0.9.22.0.1\scripts\client\gui\mods (mod_offline_lan_0922_engine_updates.pyc, mod_offline_lan_0922_reward_slots.pyc and engine_updates.json) into the same folder under the game's res_mods by hand, and delete them there to remove the pack.

Remove
------
  Close the game, then run _engine_updates\remove_engine_updates.ps1 the same way. The files are deleted and the offline mod runs exactly as before.

What else is in here
--------------------
  docstrings.txt      What the log analysis found, what every part of the add-on does and why, and what was measured.
  install_engine_updates.ps1, remove_engine_updates.ps1   Install and remove this pack.
  ported_mods_engine.ps1   The installer all the packs share (the same file in each).
  installed_files.txt The 3 files the installer puts into res_mods\0.9.22.0.1.
  addon\              The add-on's source (Python 2.7) and the shipped settings file.
  server\             The module the shared installer puts into the offline launcher's LAN server for the tank packs' bots, the same file as in the tank packs. This pack adds nothing to the server.
  tools\              refresh_payload.py (builds payload\ from addon\), perf_report.py, fingerprints.py and run_tests.py; see tools\docstrings.txt.
  tests\              The equivalence tests and timings; see tests\docstrings.txt.
  build\              Test results, the log summaries of 2026-12-14 and a trial install in an empty folder. Kept with the sources, not in the download.
  payload\            The files that get installed.
