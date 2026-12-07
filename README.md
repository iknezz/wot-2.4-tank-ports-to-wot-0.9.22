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
![Download](https://img.shields.io/badge/download-coming%20soon-6e7681?style=for-the-badge)

<br>

[What you get](#-what-you-get) •
[Tanks](#-ported-tanks) •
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
| 🛒 **In the Store** | Ported premium tanks sit in the in-game Store next to the stock gold tanks. |
| 💰 **Real economy** | Buy for gold, sell for credits, with module and shell prices carried over from 2.4. |
| 🎨 **Styles and paints** | A new ported tank gets every style that fits it and the same Exterior paint list as your other tanks of its tier. |
| 🤖 **Bots drive them too** | Each tank ships with bot loadouts for every bot skill level, so you will meet it on the enemy team as well. |
| 🌐 **LAN ready** | Works in single player and in LAN battles when every player has the bundle installed. |
| 🧹 **Clean uninstall** | One script removes every file, restores what other mods had there, and leaves your saves alone. |

## 🚜 Ported tanks

| Tank | Nation | Tier | Class | Type | Store price | Sells for |
|---|---|:---:|---|---|---:|---:|
| **BZT-70** | 🇨🇳 China | X | Heavy | Premium | 22,500 gold | 4,500,000 credits |

<details>
<summary><b>BZT-70 details</b></summary>

<br>

| Module | Price |
|---|---:|
| Gun: 180 mm ZPL-70 | 300,000 credits |
| Engine | 120,000 credits |
| Chassis | 80,000 credits |
| Turret | 80,000 credits |
| Radio | 55,000 credits |

| Shell | Price |
|---|---:|
| AP | 2,176 credits |
| HE | 2,160 credits |
| HEAT | 8,800 credits |

Modules come fitted and are not sold separately.

</details>

More tanks are on the way. Every port is built with the same toolchain.

## 🗺️ Roadmap

Two releases are planned:

| | Release | What is in it | Status |
|:---:|---|---|:---:|
| 🇵🇱 🇮🇹 | **Release 1: New nations** | The full **Polish** and **Italian** tech trees, two nations the 0.9.22 client never had as complete trees. | 🚧 In progress |
| ⭐ | **Release 2: Handpicked tanks** | A curated selection of standout tanks from WoT 2.4, ported one by one to 0.9.22. | 📝 Planned |

Both releases come with the UI fixes below and with full sources.

## 🖥️ UI fixes

A tank the client has never heard of breaks its interface in small ways. These are fixed:

- **Battle icons.** The Tab screen, the team lists and the markers above vehicles show each ported tank's own icon instead of a blank.
- **Store listing.** Ported tanks appear in the Store with a correct price, in unlocked saves and career saves alike.
- **Selling.** The sell dialog shows a real credit value, the same way it does for stock tanks.
- **Exterior list.** Special paints that the client only lists while they are applied show up on ported tanks just as they do on your other tanks of that tier.
- **Names and descriptions.** Tank, module and shell names are in the client's own text files, so nothing shows a raw key.

## 📦 Install

> [!IMPORTANT]
> 🚧 **Coming soon.** The download is not published yet. The bundle, `WoT2.4 Ports to WoT0.9.22.rar`, will appear on the [Releases](../../releases) page with full sources once the ports and UI fixes are complete. Two releases are planned, see the [roadmap](#️-roadmap). The steps below describe how it will install.

**You need:** WoT 0.9.22.0.1 HD with the [offline LAN mod](https://github.com/colorfulmeans/wot-0.9.22-offline-battles) 1.1.3.

1. Close the game and the offline launcher.
2. Download `WoT2.4 Ports to WoT0.9.22.rar` from [Releases](../../releases) (coming soon) and extract it into the game folder, so that `_tank_ports` sits next to `WorldOfTanks.exe`.
3. Right-click `_tank_ports\install_tank_ports.ps1` and choose **Run with PowerShell**, or run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File "_tank_ports\install_tank_ports.ps1"
   ```

   For a game in another folder, add `-GameDir "D:\path\to\game"`.
4. Start the game through the offline launcher as usual.

> [!TIP]
> After the offline launcher is updated or reinstalled, run the install script again. The update replaces the server files, and until the script has run bots will not drive ported tanks. Battles keep working either way.

## 🗑️ Remove

Close the game and run `_tank_ports\remove_tank_ports.ps1` the same way.

Every installed file is deleted, files of other mods are put back, empty folders are cleaned up, and the LAN server file returns to exactly what it was. Saves need no change.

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

</details>

<details>
<summary><b>Good to know</b></summary>

<br>

- Without the offline LAN mod the tanks still load, but they have no price and get no styles.
- If another mod replaces the same files (a nation's `list.xml`, or the battle icon atlases), whichever was installed last wins. The installer keeps the other mod's copies and the remover puts them back.
- Career saves get no free styles, the same as with stock tanks.
- The client log has `[Ported Tanks]` lines that say how many tanks were priced and how many have bot loadouts.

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
