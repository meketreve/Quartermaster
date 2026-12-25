# Protocolo Ghost: o que o Quartermaster ainda não usa

Base: [referência do tylerstraub](https://github.com/tylerstraub/eve-frontier-ghost-protocol), build 3871971: 302 comandos e 44 eventos.
O Quartermaster cita 40 comandos e não assina nenhum evento. A contagem vem de busca pelo nome no código.

O jogo fala JSON-RPC direto (`handshake`, `ping`, `pair`, `catalog`, `call`, `subscribe`, `control_*`). O MCP do `ghostprotocol.exe`, usado no projeto `eve frontier`, expõe os mesmos comandos; o Quartermaster conecta direto. Falta usar `subscribe`.

## Implementado em 22/12/2026

Tela **Ops** (`#ops`), com botões sobre uma lista fixa de comandos
(`src/shipmind/ops.py`): eventos e alertas, nave, combate, carga, registros,
frota, tribo, construção e carteira. Também viagem e notas no Atlas, automações
novas e modos do overlay. O inventário abaixo é o retrato de antes disso.

Fora de propósito: campo de comando livre, transferência de moeda e ações
irreversíveis (autodestruição, assinatura de transações, apagar ou alijar).

## Eventos (nenhum usado)

`chat_message`, `attacked_by`, `hull_critical`, `hull_low`, `lock_released`, `locked_by`, `target_locked`, `target_lost`, `fleet_broadcast`, `fleet_invite`, `fleet_invite_declined`, `fleet_joined`, `fleet_left`, `fleet_member_changed`, `fleet_member_joined`, `fleet_member_left`, `industry_job_ready`, `keeper_message`, `game_message`, `notification`, `server_shutdown`, `beam_failed`, `beam_hit_changed`, `came_to_rest`, `cast_arrived`, `collision`, `dock_changed`, `jumped`, `object_added`, `object_removed`, `speed_reached`, `warp_finished`, `warp_started`, `prompt_opened`, `death_screen`, `respawn_map`, `scan_finished`, `shell_injured`, `status_effect_armed`, `status_effect_disarmed`, `status_effect_triggered`, `fuel_low`, `module_empty`, `ship_lost`

## Comandos não usados

`*` = age no jogo (muda estado).

### Conta (2 de 2)

`enter_game`\*, `list_characters`

### Interface do jogo (8 de 9)

`clear_lines`\*, `draw_line`\*, `get_render_off`, `get_view`, `list_keys`, `open_view`\*, `press_key`\*, `set_render_off`\*

### Construção e estruturas (22 de 22)

`build_structure`, `cancel_construction`, `check_placement`, `deposit_fuel`, `deposit_items`, `dismantle_structure`, `edit_structure_details`\*, `get_deposit`, `get_gate`, `get_node_fuel`, `get_structure_details`, `get_turret`, `link_gate`\*, `list_build_options`, `list_my_structures`, `load_turret`\*, `publish_location`\*, `rename_structure`\*, `set_gate_destination`\*, `set_structure_online`\*, `set_structure_transponder`\*, `unlink_gate`\*

### Carga e comércio (22 de 25)

`activate_trade_protocol`, `buy_from_trader`, `buy_lenses`, `get_dock_services`, `get_relay`, `get_trader`, `jettison`, `launch_item`\*, `list_container`, `list_dock_hold`, `list_storage`, `move_to_container`\*, `put_in_storage`\*, `refuel_at_dock`\*, `repackage_item`, `sell_feral_data`, `sell_to_trader`, `split_stack`\*, `stack_all`\*, `take_from_container`\*, `take_from_dock`\*, `take_from_storage`\*

### Blockchain (Sui) (7 de 7)

`build_move_call`, `find_services`, `get_chain_account`, `get_structure_chain`, `publish_move_package`, `read_dapp_page`, `set_structure_extension`

### Combate (10 de 13)

`aim_weapon`\*, `cancel_lock`\*, `fire_weapon`\*, `get_beam_end`, `list_kill_reports`, `lock_target`\*, `ready_module`\*, `select_target`\*, `stop_weapon`\*, `unlock_target`\*

### Contatos (8 de 8)

`add_contact`\*, `block_contact`\*, `edit_contact`\*, `find_character`, `list_contacts`, `manage_contact_labels`\*, `remove_contact`\*, `set_tribe_contact`\*

### dApps (3 de 3)

`preview_dapp_transaction`\*, `sign_dapp_message`\*, `sign_dapp_transaction`

### Frota (32 de 32)

`advertise_fleet`\*, `answer_fleet_join_request`\*, `apply_to_fleet`\*, `clear_watchlist`\*, `create_fleet`\*, `create_squad`\*, `create_wing`\*, `delete_squad`\*, `delete_wing`\*, `fleet_broadcast`\*, `get_fleet`, `get_fleet_structure`, `invite_to_fleet`\*, `kick_fleet_member`\*, `leave_fleet`\*, `list_fleet_adverts`, `list_fleet_broadcasts`, `list_fleet_join_requests`, `list_fleet_moves`, `make_fleet_leader`\*, `move_fleet_member`\*, `regroup_fleet`\*, `remove_fleet_advert`\*, `rename_squad`\*, `rename_wing`\*, `respond_fleet_invite`\*, `set_auto_join_squad`\*, `set_takes_fleet_warp`\*, `tag_target`\*, `warp_fleet_to`\*, `warp_to_member`\*, `watch_squad`\*

### Ghosts (personagens) (2 de 2)

`create_ghost`\*, `list_ghost_starts`

### Indústria (9 de 18)

`assign_builder`\*, `construct_planned_section`\*, `deliver_section`\*, `get_build_plan`, `jettison_section`\*, `list_deliver_ports`, `plan_section`\*, `preview_recipe`, `remove_planned_section`\*

### Keeper (2 de 2)

`dismiss_keeper_message`\*, `get_keeper_message`

### Mensagens (2 de 2)

`list_game_messages`, `list_notifications`

### Mineração (2 de 5)

`aim_mining`\*, `get_rock_analysis`

### Navegação (41 de 57)

`add_waypoint`\*, `berth`\*, `board_berthed_ship`\*, `board_ship`\*, `cancel_docking`\*, `cast_abort`\*, `cast_commit`\*, `cast_plot`\*, `charge_torches`\*, `clear_route`\*, `deploy_cast`\*, `dock`\*, `eject_berthed_ship`\*, `get_berth`, `get_cast_quote`, `get_cast_status`, `get_jump_drive_range`, `get_merge_preview`, `get_route`, `initiate_static_cast`\*, `jump`\*, `jump_drive`\*, `jump_gate`\*, `launch_berthed_ship`\*, `list_beacons`, `list_cast_targets`, `list_dock_ports`, `list_landmarks`, `list_ships`, `list_sites`, `list_visible_structures`, `merge_section`\*, `remove_waypoint`\*, `set_flight_input`\*, `set_route`\*, `set_throttle`\*, `undock`\*, `undock_berth`\*, `warp_to`\*, `warp_to_beacon`\*, `warp_to_structure`\*

### Objetivos e tutorial (6 de 6)

`get_guidance`, `list_markers`, `list_objectives`, `restart_tutorial`\*, `skip_objective`\*, `skip_tutorial`\*

### Falar com o jogador (2 de 2)

`ask_player`\*, `notify_player`\*

### Caixas de diálogo do jogo (2 de 2)

`answer_prompt`\*, `list_prompts`

### Respawn (3 de 3)

`get_respawn_state`, `respawn_at`\*, `sever_connection`\*

### Varredura (2 de 2)

`directional_scan`\*, `list_signatures`

### Shell (personagem) (18 de 19)

`activate_shell`\*, `ascend`\*, `awaken_shell`\*, `create_crown`\*, `crown_shell`\*, `delete_crown`, `delete_memory`, `delete_raiment`, `fit_crown`\*, `fit_raiment`\*, `get_character_sheet`, `get_shell_status`, `list_nest`, `rename_shell`\*, `sedate_shell`\*, `store_shell_in_nest`\*, `take_shell_from_nest`\*, `uncrown_shell`

### Nave e módulos (35 de 39)

`abort_self_destruct`\*, `clear_spent_charges`\*, `deploy`\*, `detach_section`, `get_assembly_panel`, `get_room_ammo`, `get_ship_stats`, `get_transponder_mode`, `install_exterior_module`\*, `install_module`\*, `link_modules`\*, `list_charges`, `list_exterior_spots`, `list_fit_spots`, `list_hardpoints`, `list_module_links`, `list_sections`, `load_charge`\*, `load_turret_from_rack`\*, `move_module`\*, `refuel`\*, `rename_ship`\*, `self_destruct`, `set_assembly_module_online`\*, `set_assembly_power`\*, `set_room_ammo`\*, `set_root_section`\*, `set_ship_power`\*, `set_transponder_mode`\*, `show_info`, `swap_worn_charges`\*, `uninstall_module`\*, `unlink_modules`\*, `unload_charge`\*, `use_item`

### Tribo (15 de 15)

`answer_tribe_application`\*, `apply_to_tribe`\*, `audit_tribe_member`, `create_tribe`, `edit_tribe_details`\*, `edit_tribe_title`\*, `expel_tribe_member`\*, `get_tribe`, `list_tribe_applications`, `list_tribe_members`, `list_tribe_pending_expulsions`, `list_tribe_titles`, `quit_tribe`\*, `send_tribe_invitation`\*, `set_tribe_member`\*

### Carteira (7 de 7)

`exchange_currency`, `get_wallet`, `get_wallet_overview`, `give_money`, `give_shares`, `list_shares`, `list_wallet_transactions`

## Do projeto `eve frontier`, ainda não aqui

- Fila de produção (adicionar, pausar, remover) e produção em cadeia com um clique.
- Alertas de nave: casco, combustível e carga, com painel próprio.
- Parar automações com casco abaixo de um limite.
- Overlay com clique atravessando e visível só com o jogo em primeiro plano.
- Onde achar um material (`scout.mjs`, `where.mjs`) e árvore de insumos (`bom.mjs`).
- Histórico de locais visitados e base local de itens e receitas.
- Objetivos e missão atual.
- Ativar e desativar módulos com perfis de segurança (`module.mjs`).
- Executor de qualquer comando, com confirmação para os perigosos.
- Rota até um alvo, abortando em dano, hostil ou carga cheia (`autopilot.mjs`).
- Editor das configurações gráficas do cliente (`dat-settings.py`).

## Do EF-Map, ainda não aqui

Detalhes em [ef-map.md](ef-map.md). Faltam: viajar até um sistema pelo atlas,
rotas ponto a ponto, notas e favoritos por sistema, auto-mine com dois lasers e
reposição de lente e coolant, leitura dos logs do jogo, mapa 3D comunitário,
planejador de catapultas, killboard, fitting e mercado.
