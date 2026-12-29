# Loot table dos contêineres

O que já vimos dentro de cada tipo de contêiner no EVE Frontier. Cresce a cada
contêiner aberto. Com poucas amostras, a tabela diz o que **pode** vir, não a
chance de vir.

## Resumo por tipo

"Amostras" conta só contêineres cujo conteúdo foi lido antes de alguém pegar algo.

| Tipo | Amostras | Conteúdo visto (quantidade) |
|---|---|---|
| C-Container | 2 | C-Salt (26 a 37 kg) |
| Container | 3 | D-Fuel (123 a 145 kg), Coolant Gel (487 a 915 kg), Brine (10 a 11 kg), Debris (2 a 10), Structural Plate (92 a 126), Structural Brace (1), Recycled M-Lens (1), Cargo Blister (1), Cutting Laser (1), Crude Matter Extractor (1) |
| Insulated Tank | 1 | Brine (33 kg) |
| Utility Container | 1 | Nickel-iron (2.111 kg), Silica (143 kg) |
| Reinforced Transport Container | 2 | Feral Data (4), Feral Echo (4), Contaminated Neuron (1 a 3), Fossilized Exotronics (4 a 5), Propellant Grain (530 a 588), D-Fuel (112 a 138 kg), Catalytic Dust (1), Mummified Corpse (1) |
| Luthier Wreck (Spilled Cargo) | 2 | Thruster Chamber (4 a 5), Structural Plate (286 a 463), Signal Wiring (47), Control Frame (7) |
| Inoculation Supply Locker | 0 | nada lido; a descrição do jogo diz que guarda doses de Psyche Inoculation |
| Damaged Drifting Cache | 0 | nada lido |
| Miner Wrecks | 0 | nada lido |
| Freighter Wreck | 0 | nada lido |
| Hauler Wreck | 0 | nada lido |

A descrição do Utility Container fala em "Utility Component A", mas a amostra
não tinha nenhum.

## Registro

Uma linha por conteúdo visto. Os contêineres **reabastecem**: em 23/12 vários
que estavam vazios às 18:22 voltaram com o mesmo ID e conteúdo novo. O mesmo ID
só conta como nova amostra depois de ter aparecido com `emptied: true`.

| Data | Tipo | ID | Conteúdo |
|---|---|---|---|
| 2026-12-23 | Container | 9223372036838450703 | D-Fuel 145 kg; Coolant Gel 915 kg; Recycled M-Lens 1; Brine 10 kg; Debris 10; Structural Plate 126 |
| 2026-12-23 | Container | 9223372036836150139 | Cargo Blister 1 |
| 2026-12-23 | C-Container | 9223372036829578570 | C-Salt 26 kg |
| 2026-12-23 | Utility Container | 9223372036841952446 | Nickel-iron 2.111 kg; Silica 143 kg |
| 2026-12-23 | Insulated Tank | 9223372036825656718 | Brine 33 kg |
| 2026-12-23 | C-Container | 9223372036829578570 | C-Salt 37 kg (reabastecido) |
| 2026-12-23 | Container | 9223372036836150139 | Cutting Laser 1; D-Fuel 123 kg; Coolant Gel 487 kg; Crude Matter Extractor 1; Brine 11 kg; Debris 2; Structural Plate 92; Structural Brace 1 (reabastecido) |
| 2026-12-26 | Luthier Wreck (Spilled Cargo) | 9223372036827966610 | Thruster Chamber 4; Structural Plate 463 |
| 2026-12-26 | Luthier Wreck (Spilled Cargo) | 9223372036847200152 | Signal Wiring 47; Thruster Chamber 5; Structural Plate 286; Control Frame 7 |
| 2026-12-26 | Reinforced Transport Container | 9223372036825946501 | Feral Data 4; Feral Echo 4; Contaminated Neuron 1; Fossilized Exotronics 5; Propellant Grain 530; D-Fuel 138 kg; Catalytic Dust 1 |
| 2026-12-26 | Reinforced Transport Container | 9223372036849072826 | Contaminated Neuron 3; Fossilized Exotronics 4; Mummified Corpse 1; D-Fuel 112 kg; Propellant Grain 588 |

## Como acrescentar

1. `list_nearby` com `group_ids: [306]` lista os contêineres; `emptied: true`
   quer dizer que já foi esvaziado e não serve de amostra.
2. `list_container` com o `ball_id` lê o conteúdo sem pegar nada. O jogo
   avisa que é preciso estar a até 2.500 m, embora um já tenha aberto a 3,6 km.
3. Acrescente a linha no registro e atualize o resumo.
