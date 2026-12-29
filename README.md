# Quartermaster

Production, upkeep and an overlay for EVE Frontier, for one player on their own
Windows computer. It talks to the running game through the game's own access for
external programs, which you approve inside the game.

- **Production**: sees the Schemas you track in the game, works out the missing
  parts and makes them on every free facility. Finished jobs go to cargo.
- **Upkeep**: refuel, hull repair, refining, minimum stock and consumables.
- **Safety**: proximity alarm, lines to threats and targets in space.
- **Panel and overlay**: a page in the browser, or a small window over the game.

Every switch is off on a new installation. There is no map view and no autopilot
of our own.

## Use

Download `Quartermaster.exe` from the
[latest release](https://github.com/meketreve/Quartermaster/releases/latest) and open it
with the game running. It needs nothing else. It is not signed, so Windows may warn
about it.

### From the code

Needs [uv](https://docs.astral.sh/uv/) and Node.

```powershell
npm.cmd --prefix web ci
npm.cmd --prefix web run build
uv tool install --editable .
quartermaster pair      # then approve it in the game
quartermaster start     # the panel is at http://127.0.0.1:8751/
quartermaster overlay
```

Or, after the two `npm` commands, run `uv sync` once, then double click
`Quartermaster.bat`. It pairs, starts and opens the panel, and offers the overlay.

`quartermaster doctor` says what is missing. `quartermaster import-shipmind` copies
lists, notes and settings from Shipmind's add-ons, with the switches off. The two
programs do the same work, so Quartermaster does not start while Shipmind runs.

Your data stays in `~/.quartermaster`, and the access in the Windows Credential
Manager. Quartermaster never asks for the wallet.

## Development

```powershell
uv run pytest
uv run pyright
uv run ruff check --select E,F,I --ignore E501 .
npm.cmd --prefix web run check
npm.cmd --prefix web test
```

`npm.cmd --prefix web run dev` shows pages as you edit them, with data from the
running host. See [design](docs/design.md) and [what we know about the game](docs/game.md).

## Licence

[MIT](LICENSE). A fan project, not affiliated with CCP Games.
