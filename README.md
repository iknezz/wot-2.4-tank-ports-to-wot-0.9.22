<div align="center">

# 🛡️ WoT 2.4 Tank Ports to WoT 0.9.22

### Modern tanks. Classic client.

**Tanks from World of Tanks 2.4, converted to run in the 0.9.22 HD client,<br>
with a handful of UI fixes so they look and behave like they were always there.**

<br>

![Client](https://img.shields.io/badge/client-0.9.22.0.1%20HD-c8102e?style=for-the-badge)
![Source](https://img.shields.io/badge/tanks%20from-WoT%202.4-f5a623?style=for-the-badge)
![Offline mod](https://img.shields.io/badge/offline%20LAN%20mod-1.1.3-2ea44f?style=for-the-badge)
![Platform](https://img.shields.io/badge/platform-Windows-0078d6?style=for-the-badge)
![License](https://img.shields.io/badge/license-GPL--3.0-8250df?style=for-the-badge)
[![Download](https://img.shields.io/badge/download-New%20Nations%20v1.1-2ea44f?style=for-the-badge&logo=github)](https://github.com/iknezz/wot-2.4-tank-ports-to-wot-0.9.22/releases/latest)

<br>

### 🇮🇹 🇵🇱 [New Nations v1.1 is out: the full Italian and Polish tech trees, 70 tanks](https://github.com/iknezz/wot-2.4-tank-ports-to-wot-0.9.22/releases/latest)

<sub>v1.1 fixes battles that ended in a system failure on some PCs, the Italian crew flag and portraits, the Store entry for Italy, and gives Polish and Italian tanks their own national emblems.</sub>

<br>

[What you get](#-what-you-get) •
[Tanks](#-ported-tanks) •
[Tech trees](#-ported-tech-trees) •
[Roadmap](#️-roadmap) •
[UI fixes](#-ui-fixes) •
[Install](#-install) •
[Remove](#-remove) •
[How it works](#-how-it-works) •
[Credits](#-credits)

</div>

---

## 🎯 What is this?

World of Tanks 0.9.22 is the last client before the 1.0 engine switch, and for many players still the best one. It also stopped getting new tanks in 2018.

This mod fixes that. It takes tanks that only exist in **World of Tanks 2.4** and converts them, models, collision, textures, stats, strings and icons, into the formats the **0.9.22 HD** client understands. The result plays in offline battles with bots or with friends on a LAN, on top of the [offline battles mod](https://github.com/colorfulmeans/wot-0.9.22-offline-battles) this repository is forked from.

> [!NOTE]
> You bring your own 0.9.22.0.1 HD client. Nothing here connects to, or works on, any official server.

## ✨ What you get

| | |
|---|---|
| 🚜 **Real ports, not reskins** | Each tank keeps its own model, armour, guns, modules, shells and stats from 2.4. |
| 🌳 **Whole tech trees** | Italy arrives as an eleventh nation and Poland gets a full tree, both with their own tab in the research screen. |
| 🔬 **Research as in 2.4** | Research tanks unlock with experience from the tank before them, starting from a free tier I tank in a new career save. |
| 🎖️ **Italian crews** | Italian names, portraits and ranks from 2.4, an Italian crew voice and an Italian ration of their own. |
| 🛒 **In the Store** | Ported premium tanks sit in the in-game Store next to the stock gold tanks. |
| 💰 **Real economy** | Buy for gold, sell for credits, with module and shell prices carried over from 2.4. |
| 🎨 **Styles and paints** | A new ported tank gets every style that fits it and the same Exterior paint list as your other tanks of its tier. |
| 🤖 **Bots drive them too** | Each tank ships with bot loadouts for every bot skill level, so you will meet it on the enemy team as well. |
| 🌐 **LAN ready** | Works in single player and in LAN battles when every player has the bundle installed. |
| 🧹 **Clean uninstall** | One script removes every file, restores what other mods had there, and leaves your saves alone. |

## 🚜 Ported tanks

Three handpicked tier X premiums so far. Each costs 22,500 gold in the Store and sells for 4,500,000 credits. They are coming in [Release 2](#️-roadmap), together with more tanks that are being ported now.

| Tank | Nation | Tier | Class | Gun | Shells |
|---|---|:---:|---|---|---|
| **BZT-70** | 🇨🇳 China | X | Heavy | 180 mm ZPL-70 | AP, HE, HEAT |
| **FV4602 Victorious** | 🇬🇧 UK | X | Heavy | 140 mm L33A1 | AP, APDS, HESH |
| **AMX 29 Belier** | 🇫🇷 France | X | Medium | 127 mm CN-127-F1 | APCR, HEAT, HE |

<details>
<summary><b>What differs from 2.4</b></summary>

<br>

The 0.9.22 client has no autoreloader and none of the newer vehicle mechanics, so a few tanks are adapted:

| Tank | Change |
|---|---|
| **BZT-70** | None. |
| **FV4602 Victorious** | The combat throttle ability is left out. The turbine uses the Chieftain Mk. 6 engine sound. |
| **AMX 29 Belier** | The two-shell autoreloader is a two-shell clip: shots 3 s apart, then 28 s to reload. |

</details>

More tanks are on the way. Every port is built with the same toolchain.

## 🌳 Ported tech trees

Two whole nations, research tanks and premiums, **70 tanks** in total. **Available now in [New Nations v1.1](https://github.com/iknezz/wot-2.4-tank-ports-to-wot-0.9.22/releases/latest).**

| Nation | Research tanks | Premium tanks | Total | What is new in 0.9.22 |
|---|:---:|:---:|:---:|---|
| 🇮🇹 **Italy** | 20 | 13 | **33** | A whole eleventh nation: tech tree tab with the Italian flag, Italian crews, crew voice and ration. |
| 🇵🇱 **Poland** | 22 | 15 | **37** | 0.9.22 only had Polish crews and one tank, the Pudel. Now it has its own tab with the full tree. |

Research tanks are researched with experience from the previous tank, as in 2.4. Premium tanks are sold in the Store for gold. Prices are those of the 2.4 client.

<details>
<summary><b>🇮🇹 Italy: all 33 tanks</b></summary>

<br>

**Research tanks**

| Tier | Medium / Light | Heavy | Tank destroyer |
|:---:|---|---|---|
| I | Fiat 3000 (light) | | |
| II | M14/41 | | |
| III | M15/42 | | |
| IV | P26/40 | | |
| V | P.43 | | Semovente M41 |
| VI | P.43 bis | | Semovente M43 Bassotto |
| VII | P.43 ter | Carro d'assalto P.88 | SMV CC-56 |
| VIII | P.44 Pantera | Progetto CC55 mod. 54 | SMV CC-67 |
| IX | Prototipo Standard B | Progetto C50 mod. 66 | Controcarro 1 Mk. 2 |
| X | Progetto M40 mod. 65 | Rinoceronte | Controcarro 3 Minotauro |

**Premium tanks**

| Tier | Tank | Class | Price |
|:---:|---|---|---:|
| III | M16/43 Sahariano | Medium | 950 gold |
| VIII | Progetto M35 mod. 46 | Medium | 8,400 gold |
| VIII | Bisonte C45 | Heavy | 8,900 gold |
| VIII | SMV CC-64 Vipera | Tank destroyer | 8,500 gold |
| VIII | Prototipo 6 | Medium | 8,200 gold |
| IX | Toro | Heavy | 10,800 gold |
| IX | Felice | Medium | 10,450 gold |
| IX | Serpente | Medium | 10,450 gold |
| IX | Donnola | Light | 8,825 gold |
| IX | Predatore | Medium | 10,200 gold |
| X | Carro da Combattimento 45 t | Medium | 22,500 gold |
| X | Lion | Medium | 22,500 gold |
| X | Coccodrillo | Medium | 22,500 gold |

</details>

<details>
<summary><b>🇵🇱 Poland: all 37 tanks</b></summary>

<br>

**Research tanks**

| Tier | Light / Heavy | Medium | Tank destroyer |
|:---:|---|---|---|
| I | 4TP (light) | | |
| II | 7TP (light) | | |
| III | 10TP (light) | | |
| IV | 14TP (light) | | |
| V | 25TP KSUST II (medium) | DS PZInz | SDP 40 Zadymka |
| VI | 40TP Habicha (medium) | B.U.G.I. | SDP 44 Burza |
| VII | 45TP Habicha | CS-44 | SDP 57 Gowika |
| VIII | 53TP Markowskiego | CS-53 | SDP 58 Kilana |
| IX | 50TP Tyszkiewicza | CS-59 | SDP 60 Gonkiewicza |
| X | 60TP Lewandowskiego | CS-63 | NC 70 Blyskawica |

**Premium tanks**

| Tier | Tank | Class | Price |
|:---:|---|---|---:|
| II | TKS z n.k.m. 20 mm | Light | 750 gold |
| VI | Pudel | Medium | Stock 0.9.22 tank, joins the tree |
| VI | T-34-85 Rudy | Medium | 3,100 gold |
| VIII | 50TP prototyp | Heavy | 8,600 gold |
| VIII | CS-52 LIS | Medium | 6,600 gold |
| VIII | 56TP | Heavy | 8,800 gold |
| VIII | CS-52 C | Medium | 7,400 gold |
| VIII | SDP wz 66 Grom | Tank destroyer | 8,800 gold |
| VIII | CS-53/56 Wojtek | Medium | 8,100 gold |
| VIII | Husarz | Tank destroyer | 8,400 gold |
| VIII | Krazownik | Heavy | 8,550 gold |
| IX | CC-46 Pancernik | Heavy | 10,900 gold |
| IX | 63TP Rycerski | Heavy | 10,950 gold |
| IX | Kolczatka | Tank destroyer | 10,350 gold |
| X | Wz. 64GC Bzyg | Heavy | 22,500 gold |

</details>

<details>
<summary><b>What differs from 2.4</b></summary>

<br>

- **Autoreloaders become clips.** The Italian autoreloader tanks fire their shells as a clip, then reload the whole clip in the summed time of the 2.4 shell reloads.
- **No siege mode.** The CS-63, CS-52 C and Serpente drive without their second mode.
- **No dual gun.** The Serpente fires as a single-gun tank.
- **No damage falloff.** The APCR shells of the Polish squeeze-bore guns lose damage with distance in 2.4. 0.9.22 has no falloff, so they deal their close-range damage at every range.
- **Tilted casemates.** Four Italian tank destroyers look as in 2.4, but a shot can leave a few centimetres off the muzzle when the gun is turned far to the side.
- **Semovente M43 Bassotto.** Its gun turns at its casemate's speed, since 0.9.22 has no separate gun traverse for it.
- **T-34-85 Rudy.** It uses the client's own Rudy models with the stats of the 2.4 Polish tank.
- **CC-46 Pancernik.** 2.4 gives it a front and a rear track loop on each side. 0.9.22 runs one loop per side, so the rear loops run and the front loops are drawn as fixed track.
- **Textures.** One Wz. 64GC Bzyg hull texture uses a format 0.9.22 cannot read and is converted to the format stock tanks use. It is a little less sharp up close. The newer tiled detail textures are left out.
- **Sounds.** 2.4 sounds the old client lacks are replaced by the closest stock ones.
- **Not ported.** Tier XI tanks for now, since 0.9.22 has no tier XI (handpicked ones are planned for [Release 3](#️-roadmap)), and the special versions 2.4 keeps out of the tree and shop.

</details>

## 🗺️ Roadmap

Three releases are planned:

| | Release | What is in it | Status |
|:---:|---|---|:---:|
| 🇵🇱 🇮🇹 | **New Nations v1.1** | The full **Polish** and **Italian** tech trees, 70 tanks, see [Ported tech trees](#-ported-tech-trees). | ✅ [Released](https://github.com/iknezz/wot-2.4-tank-ports-to-wot-0.9.22/releases/latest) |
| ⭐ | **Release 2: Handpicked tanks** | A curated selection of standout tanks from WoT 2.4, ported one by one to 0.9.22. Three so far, see [Ported tanks](#-ported-tanks). | 🚧 In progress |
| 👑 | **Release 3: Handpicked tier XI** | A selection of the tier XI tanks from WoT 2.4, brought to a client that stops at tier X. | 📝 Planned |

All releases come with the UI fixes below and with full sources.

## 🖥️ UI fixes

Small add-ons that correct the offline mod's interface. They work with or without the ported tanks.

| Fix | Before | After |
|---|---|---|
| 🛒 **Store and Depot filter panel** | The open filter panel was cut off at the bottom, and its last checkbox, "Rented vehicles", was drawn underneath the "Modules" header. | The menu is one row taller, so the whole panel fits and every checkbox is where it belongs. |
| 📡 **Ping and command cooldown** | A minimap ping or command-wheel order sent soon after another one showed a red `Error running the command` message. | The client's own cooldown message appears instead, with the real seconds left: `Command "..." suspended for N s.` |
| 🚩 **Garage vehicle filter** *(New Nations v1)* | With Italy as an eleventh nation, the flags in the vehicle filter panel next to the tank carousel ran into the Tier section below them. | The Tier section and everything under it move down by the extra row of flags. |

<details>
<summary><b>Why these happened</b></summary>

<br>

- **Filter panel.** The offline mod adds a seventh category to the Store menu, and the menu's height was made for six. The extra header took one row away from the open panel. The fix grows the menu by one row for each category above six.
- **Cooldown.** The LAN server refuses a command for 10 seconds after the last one bots answered, and the client showed every refusal as a generic error. The fix passes the cooldown on as the stock cooldown error, with the time left of the server's 10 seconds.
- **Vehicle filter.** The panel has room for two rows of flags, enough for the ten stock nations. An eleventh needs a third row. When the panel opens, the fix works out how many rows the nations need and moves the Tier section down by the rows that do not fit.

None of the fixes touches the offline mod's own package. Each is a small separate add-on in `res_mods`, removed by deleting one file.

</details>

### Ported tanks fit in

A tank the client has never heard of breaks its interface in small ways. The port bundles take care of these too:

- **Battle icons.** The Tab screen, the team lists and the markers above vehicles show each ported tank's own icon instead of a blank.
- **Store and tech tree.** Ported tanks appear in the Store with a correct price and in their nation's tech tree, in unlocked saves and career saves alike.
- **Selling.** A ported tank sells for a real credit value, the same way stock tanks do.
- **Exterior list.** Special paints that the client only lists while they are applied show up on ported tanks just as they do on your other tanks of that tier.
- **Names and descriptions.** Tank, module and shell names are in the client's own text files, so nothing shows a raw key.

## 📦 Install

**You need:** WoT 0.9.22.0.1 HD with the [offline LAN mod](https://github.com/colorfulmeans/wot-0.9.22-offline-battles) 1.1.3, and about 5 GB of free space in the game folder (2.5 GB for the extracted bundle, 2.5 GB for the installed copy).

1. Close the game and the offline launcher.
2. Download **WOT 2.4 Tech Tree Ports to WOT 0.9.22** (RAR, 1.3 GB) from [Releases](https://github.com/iknezz/wot-2.4-tank-ports-to-wot-0.9.22/releases/latest) and extract it into the game folder, so that `_techtree_ports` sits next to `WorldOfTanks.exe`.
3. Right-click `_techtree_ports\install_techtree_ports.ps1` and choose **Run with PowerShell**, or run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File "_techtree_ports\install_techtree_ports.ps1"
   ```

   For a game in another folder, add `-GameDir "D:\path\to\game"`. It takes a minute or two.
4. Start the game through the offline launcher as usual. Poland and Italy are the last two tabs of the tech tree.

> [!TIP]
> After the offline launcher is updated or reinstalled, run the install script again. The update replaces the server files, and until the script has run bots will not drive ported tanks. Battles keep working either way.
>
> The script ends by naming the LAN server it set up for bots. If it says it did not find the LAN server, start the offline launcher once, close it, and run the script again.

> [!NOTE]
> The handpicked tanks of [Release 2](#️-roadmap) come as a second bundle, `_tank_ports`, with its own `install_tank_ports.ps1`. Both bundles share one installer: install them in any order, remove either one at any time, and the other stays complete.

## 🗑️ Remove

Close the game and run `_techtree_ports\remove_techtree_ports.ps1` the same way.

Every installed file is deleted, files of other mods are put back, empty folders are cleaned up, and once no bundle is left the LAN server file returns to exactly what it was. Saves need no change: the offline mod skips vehicles the game no longer knows.

## 🔧 How it works

<details>
<summary><b>Open the hood</b></summary>

<br>

```
 WoT 2.4 client                                   WoT 0.9.22 HD client
┌───────────────┐   convert    ┌─────────────┐   install   ┌────────────────────┐
│ models        │ ───────────▶ │   payload   │ ──────────▶ │ res_mods           │
│ collision     │              │  + registry │             │ add-on (prices,    │
│ vehicle defs  │              │  + bot rows │             │   styles, paints)  │
│ strings, icons│              └─────────────┘             │ LAN server hook    │
└───────────────┘                                          └────────────────────┘
```

- **Models and collision.** 2.4 geometry and Havok collision files are converted to the 0.9.22 model, visual and primitives formats.
- **Vehicle definitions.** Sections that only exist in 2.4 are removed or translated, such as emblem slots, camouflage tiling and chassis physics.
- **Icons.** The battle and marker texture atlases are rebuilt with each ported tank's icon added and nothing else changed.
- **Add-on.** A small client add-on prices the tanks, grants styles and paints, and registers the bot loadouts.
- **Server hook.** The installer adds a five-line hook to the offline LAN server so it accepts bots in ported tanks. The remover takes it out byte for byte.
- **A new nation.** Italy is added to the client's list of nations, flags, paint colours, consumables and text files, with its own tech tree tab and the Italian crews and voice from 2.4.

**Sources.** Everything New Nations v1.1 is built from is in [`_techtree_ports/`](_techtree_ports): the converters in `tools/`, the add-on, the UI fixes, the server hook and the installer. `PORTING_STEPS.txt` explains how the trees were built and how to port another nation. The installed files themselves ship in the release archive.

</details>

<details>
<summary><b>Good to know</b></summary>

<br>

- Without the offline LAN mod the tanks still load, but they have no price, no research and get no styles.
- If another mod replaces the same files (a nation's `list.xml`, `nations.pyc`, the flags, the tree layouts or the battle icon atlases), the bundle's copy is the one in use while it is installed. The installer keeps the other mod's copies and the remover puts them back.
- Career saves get no free styles, the same as with stock tanks.
- There are no Italian styles in 0.9.22, so Italian tanks get the styles that fit every nation.
- The client log has `[Ported Tanks]` lines that say how many tanks were priced and how many have bot loadouts, and `[Store Layout]`, `[Ping Cooldown]` and `[Filter Layout]` lines for the UI fixes.

</details>

## 🙏 Credits

- **[colorfulmeans/wot-0.9.22-offline-battles](https://github.com/colorfulmeans/wot-0.9.22-offline-battles)** for the offline battles mod, bots, LAN server and launcher this fork builds on. Its README covers the launcher, saves, garage and battle features in full.
- **[pengw0048/wot-offline-battles](https://github.com/pengw0048/wot-offline-battles)** for the original project.

## ⚖️ License and disclaimer

Released under the [GPL-3.0 license](LICENSE). Third-party notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

This is an unofficial fan project, not affiliated with or endorsed by Wargaming. World of Tanks and all related names and assets are trademarks of their owners. For offline and LAN play with a client you own.

---

<div align="center">

**Roll out!** 🚩

</div>
