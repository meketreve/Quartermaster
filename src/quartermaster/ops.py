"""Button-backed access to game commands: a fixed list, never free-form input.

Generated from the protocol reference (build 3871971). Irreversible and
currency-moving commands are left out on purpose.
"""

import json
from collections.abc import Callable
from typing import cast

from aiohttp import web

from .gateway import Gateway
from .protocol import Row

READS: dict[str, str] = {
    "audit_tribe_member": "observe",
    "available_commands": "observe",
    "check_placement": "observe",
    "find_character": "observe",
    "get_assembly_panel": "observe",
    "get_beam_end": "observe",
    "get_beam_state": "observe",
    "get_berth": "observe",
    "get_build_plan": "observe",
    "get_cast_quote": "observe",
    "get_cast_status": "observe",
    "get_collision_shapes": "observe",
    "get_deposit": "observe",
    "get_direction": "observe",
    "get_dock_services": "observe",
    "get_dock_status": "observe",
    "get_fleet": "observe",
    "get_fleet_structure": "observe",
    "get_flight_input": "observe",
    "get_gate": "observe",
    "get_guidance": "observe",
    "get_jump_drive_range": "observe",
    "get_keeper_message": "observe",
    "get_map_info": "observe",
    "get_merge_preview": "observe",
    "get_node_fuel": "observe",
    "get_relay": "observe",
    "get_rock_analysis": "observe",
    "get_room_ammo": "observe",
    "get_route": "observe",
    "get_ship_state": "observe",
    "get_ship_stats": "observe",
    "get_structure_details": "observe",
    "get_system_map": "observe",
    "get_trader": "observe",
    "get_transponder_mode": "observe",
    "get_tribe": "observe",
    "get_turret": "observe",
    "get_vitals": "observe",
    "list_abilities": "observe",
    "list_beacons": "observe",
    "list_build_options": "observe",
    "list_cargo": "observe",
    "list_cast_targets": "observe",
    "list_charges": "observe",
    "list_collision_objects": "observe",
    "list_contacts": "observe",
    "list_container": "observe",
    "list_deliver_ports": "observe",
    "list_dock_hold": "observe",
    "list_dock_ports": "observe",
    "list_exterior_spots": "observe",
    "list_fit_spots": "observe",
    "list_fleet_adverts": "observe",
    "list_fleet_broadcasts": "observe",
    "list_fleet_join_requests": "fleet",
    "list_fleet_moves": "observe",
    "list_game_messages": "observe",
    "list_hardpoints": "observe",
    "list_industry": "observe",
    "list_kill_reports": "observe",
    "list_known_systems": "observe",
    "list_landmarks": "observe",
    "list_markers": "observe",
    "list_module_links": "observe",
    "list_modules": "observe",
    "list_my_structures": "observe",
    "list_nearby": "observe",
    "list_notifications": "observe",
    "list_objectives": "observe",
    "list_overview": "observe",
    "list_prompts": "observe",
    "list_recipes": "observe",
    "list_sections": "observe",
    "list_ships": "observe",
    "list_sites": "observe",
    "list_storage": "observe",
    "list_targets": "observe",
    "list_tribe_applications": "observe",
    "list_tribe_members": "observe",
    "list_tribe_pending_expulsions": "observe",
    "list_tribe_titles": "observe",
    "list_visible_structures": "observe",
    "look_around": "observe",
    "preview_recipe": "observe",
    "show_info": "observe",
}

ACTIONS: dict[str, str] = {
    "abort_self_destruct": "ship",
    "activate_module": "ship",
    "add_contact": "social",
    "add_waypoint": "nav",
    "advertise_fleet": "fleet",
    "aim_mining": "industry",
    "aim_weapon": "combat",
    "answer_fleet_join_request": "fleet",
    "answer_prompt": "observe",
    "answer_tribe_application": "social",
    "apply_to_fleet": "fleet",
    "apply_to_tribe": "social",
    "approach": "nav",
    "assign_builder": "industry",
    "berth": "nav",
    "block_contact": "social",
    "board_berthed_ship": "nav",
    "board_ship": "ship",
    "build_structure": "build",
    "cancel_construction": "build",
    "cancel_docking": "nav",
    "cancel_lock": "combat",
    "cast_abort": "ship",
    "cast_commit": "nav",
    "cast_plot": "nav",
    "charge_torches": "nav",
    "clear_route": "nav",
    "clear_spent_charges": "ship",
    "clear_watchlist": "fleet",
    "collect_output": "industry",
    "construct_planned_section": "industry",
    "create_fleet": "fleet",
    "create_squad": "fleet",
    "create_wing": "fleet",
    "deactivate_module": "ship",
    "deliver_section": "ship",
    "deploy": "ship",
    "deploy_cast": "nav",
    "deposit_items": "build",
    "detach_section": "ship",
    "dismantle_structure": "build",
    "dismiss_keeper_message": "observe",
    "dock": "nav",
    "edit_contact": "social",
    "edit_tribe_details": "social",
    "edit_tribe_title": "social",
    "eject_berthed_ship": "nav",
    "fire_weapon": "combat",
    "fleet_broadcast": "fleet",
    "fly_to": "nav",
    "initiate_static_cast": "nav",
    "install_exterior_module": "ship",
    "install_module": "ship",
    "invite_to_fleet": "fleet",
    "jettison_industry_items": "industry",
    "jump": "nav",
    "jump_drive": "nav",
    "jump_gate": "nav",
    "kick_fleet_member": "fleet",
    "launch_berthed_ship": "nav",
    "launch_item": "build",
    "leave_fleet": "fleet",
    "link_modules": "ship",
    "load_charge": "ship",
    "load_turret": "build",
    "load_turret_from_rack": "ship",
    "lock_target": "combat",
    "loot": "cargo",
    "make_fleet_leader": "fleet",
    "manage_contact_labels": "social",
    "merge_section": "ship",
    "move_fleet_member": "fleet",
    "move_module": "ship",
    "move_to_container": "cargo",
    "pause_job": "industry",
    "plan_section": "industry",
    "publish_location": "build",
    "ready_module": "ship",
    "refuel": "ship",
    "refuel_at_dock": "ship",
    "regroup_fleet": "fleet",
    "remove_contact": "social",
    "remove_fleet_advert": "fleet",
    "remove_planned_section": "industry",
    "remove_waypoint": "nav",
    "rename_ship": "ship",
    "rename_squad": "fleet",
    "rename_structure": "build",
    "rename_wing": "fleet",
    "repackage_item": "cargo",
    "respond_fleet_invite": "fleet",
    "restart_tutorial": "observe",
    "resume_job": "industry",
    "select_industry_module": "industry",
    "select_target": "combat",
    "send_tribe_invitation": "social",
    "set_assembly_module_online": "ship",
    "set_assembly_power": "ship",
    "set_auto_join_squad": "fleet",
    "set_flight_input": "nav",
    "set_flight_mode": "nav",
    "set_gate_destination": "build",
    "set_module_online": "ship",
    "set_room_ammo": "ship",
    "set_root_section": "ship",
    "set_route": "nav",
    "set_ship_power": "ship",
    "set_structure_transponder": "build",
    "set_takes_fleet_warp": "fleet",
    "set_throttle": "nav",
    "set_transponder_mode": "ship",
    "set_tribe_contact": "social",
    "set_tribe_member": "social",
    "skip_objective": "observe",
    "skip_tutorial": "observe",
    "split_stack": "cargo",
    "stack_all": "cargo",
    "start_job": "industry",
    "start_mining": "industry",
    "stop": "nav",
    "stop_job": "industry",
    "stop_mining": "industry",
    "stop_weapon": "combat",
    "swap_worn_charges": "ship",
    "tag_target": "fleet",
    "take": "cargo",
    "take_from_container": "cargo",
    "take_from_dock": "cargo",
    "undock": "nav",
    "undock_berth": "nav",
    "uninstall_module": "ship",
    "unlink_modules": "ship",
    "unload_charge": "ship",
    "unlock_target": "combat",
    "use_item": "ship",
    "warp_fleet_to": "fleet",
    "warp_to": "nav",
    "warp_to_beacon": "nav",
    "warp_to_member": "fleet",
    "warp_to_structure": "nav",
    "watch_squad": "fleet",
}

Check = Callable[[web.Request], None]


def register(app: web.Application, service: Gateway, check_host: Check) -> None:
    async def read(request: web.Request) -> web.Response:
        check_host(request)
        command = request.query.get("command", "")
        scope = READS.get(command)
        try:
            arguments = json.loads(request.query.get("args", "{}"))
        except ValueError:
            raise web.HTTPBadRequest() from None
        if scope is None or not isinstance(arguments, dict):
            raise web.HTTPBadRequest()
        state = await service.read_commands_scoped(
            [(command, cast(Row, arguments))], scope=scope
        )
        return web.json_response(state, headers={"Cache-Control": "no-store"})

    async def action(request: web.Request) -> web.Response:
        check_host(request)
        if (
            request.query_string
            or request.headers.get("Origin") != f"{request.scheme}://{request.host}"
            or request.headers.get("X-Quartermaster") != "ops"
            or request.content_type != "application/json"
        ):
            raise web.HTTPForbidden()
        try:
            body = cast(object, await request.json())
        except ValueError:
            raise web.HTTPBadRequest() from None
        if not isinstance(body, dict):
            raise web.HTTPBadRequest()
        row = cast(Row, body)
        command, arguments = row.get("command"), row.get("arguments", {})
        if command not in ACTIONS or not isinstance(arguments, dict):
            raise web.HTTPBadRequest()
        result = await service.run_command_scoped(
            command, cast(Row, arguments), scope=ACTIONS[command]
        )
        return web.json_response(result, headers={"Cache-Control": "no-store"})

    app.router.add_get("/api/ops/read", read)
    app.router.add_post("/api/ops/action", action)
