# Quartermaster

A Windows program for EVE Frontier. Read [design](docs/design.md) before changing how
it talks to the game, and [what we know about the game](docs/game.md) before assuming
how the game behaves.

- The code is ours alone. Do not copy from Shipmind's core: it has no licence.
- Keep solutions simple, and checks proportional to the change. Commands are in the
  [README](README.md#development).
- Tests use the fake game in `tests/fake_game.py` and never the player's own files.
- Live checks must not disturb the player: ask before anything that acts on the ship.
- Never run it together with Shipmind.
- Browser checks use a throwaway profile, never the player's.
- Build the exe only when asked.
- Record every container opened in the game in [the loot table](docs/loot-table.md).
