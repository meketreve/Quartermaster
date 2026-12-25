"""Industry planning: BOM, producibility, and stock targets (read-only)."""

# pyright: basic

from __future__ import annotations

from collections import defaultdict
from typing import Any

Row = dict[str, Any]


def _num(v: object, default: float = 0.0) -> float:
    return (
        float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else default
    )


def _int(v: object) -> int | None:
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    return None


def _text(v: object) -> str:
    return str(v) if isinstance(v, str) else ""


# The game counts only this many stacks of a type for recipes, largest first.
STACKS = 64


def countable(items: list[Row]) -> dict[int, float]:
    """Cargo by type ID as recipes count it."""
    stacks: defaultdict[int, list[float]] = defaultdict(list)
    for item in items:
        if (kind := _int(item.get("type_id"))) is not None:
            stacks[kind].append(_num(item.get("quantity")))
    return {k: sum(sorted(v)[-STACKS:]) for k, v in stacks.items()}


def cargo_index(cargo_items: list[Row]) -> dict[int, float]:
    have: dict[int, float] = {}
    for it in cargo_items:
        tid = _int(it.get("type_id"))
        if tid is None:
            continue
        have[tid] = have.get(tid, 0.0) + _num(it.get("quantity"))
    return have


def cargo_by_name(cargo_items: list[Row]) -> dict[str, float]:
    have: dict[str, float] = {}
    for it in cargo_items:
        name = _text(it.get("type_name") or it.get("name")).lower()
        if not name:
            continue
        have[name] = have.get(name, 0.0) + _num(it.get("quantity"))
    return have


def recipe_index(recipes: list[Row]) -> dict[int, list[Row]]:
    by_output: dict[int, list[Row]] = {}
    for r in recipes:
        for out in r.get("outputs_per_run") or []:
            tid = _int(out.get("type_id"))
            if tid is None:
                continue
            by_output.setdefault(tid, []).append(r)
    return by_output


def find_recipe(recipes: list[Row], target: str) -> Row | None:
    t = target.lower().strip()
    if not t:
        return None
    # exact output name first
    for r in recipes:
        for out in r.get("outputs_per_run") or []:
            if _text(out.get("name")).lower() == t:
                return r
    for r in recipes:
        if _text(r.get("name")).lower() == t:
            return r
    # partial
    for r in recipes:
        for out in r.get("outputs_per_run") or []:
            name = _text(out.get("name")).lower()
            if t in name or name in t:
                return r
    for r in recipes:
        name = _text(r.get("name")).lower()
        if t in name or name in t:
            return r
    return None


def plan_recipe(
    target_recipe: Row,
    runs: int,
    have: dict[int, float],
    by_output: dict[int, list[Row]],
    depth: int = 2,
) -> Row:
    runs = max(1, runs)
    inputs_plan = []
    missing: list[Row] = []
    steps: list[Row] = []
    can_build = True
    # work on a copy so nested planning doesn't double-spend
    remaining = dict(have)
    for inp in target_recipe.get("inputs_per_run") or []:
        need = _num(inp.get("per_run")) * runs
        tid = _int(inp.get("type_id"))
        name = _text(inp.get("name"))
        unit = _text(inp.get("unit"))
        have_qty = remaining.get(tid, 0.0) if tid is not None else 0.0
        miss = max(0.0, need - have_qty)
        option: Row = {
            "name": name,
            "type_id": tid,
            "need": need,
            "have": have_qty,
            "missing": miss,
            "unit": unit,
        }
        if tid is not None and miss <= 0:
            remaining[tid] = have_qty - need
            option["status"] = "ok"
        else:
            # try to produce via sub-recipe (only when we know the type_id)
            producers = by_output.get(tid, []) if tid is not None else []
            if producers and depth > 0:
                prod = producers[0]
                per_run_out = 0.0
                for out in prod.get("outputs_per_run") or []:
                    if _int(out.get("type_id")) == tid:
                        per_run_out = _num(out.get("per_run")) or per_run_out
                runs_needed = int(-(-miss // per_run_out)) if per_run_out > 0 else 0
                sub = plan_recipe(
                    prod, max(1, runs_needed), remaining, by_output, depth - 1
                )
                option["status"] = "produce" if sub.get("can_build") else "blocked"
                option["producer"] = {
                    "recipe_id": prod.get("recipe_id"),
                    "name": prod.get("name"),
                    "kind": prod.get("kind"),
                    "module_id": (prod.get("facility") or {}).get("module_id"),
                    "facility": (prod.get("facility") or {}).get("name"),
                    "runs_needed": runs_needed,
                    "seconds": _num(prod.get("run_seconds")) * max(1, runs_needed),
                    "plan": sub,
                }
                if sub.get("can_build"):
                    # Producible via sub-recipe, but NOT buildable right now (needs sub-step first).
                    can_build = False
                    steps.append(option["producer"])
                    missing.append(
                        {
                            "name": name,
                            "type_id": tid,
                            "missing": miss,
                            "unit": unit,
                            "reason": f"needs sub-production: {prod.get('name')} x{max(1, runs_needed)}",
                            "sub_recipe_id": prod.get("recipe_id"),
                            "sub_module_id": (prod.get("facility") or {}).get(
                                "module_id"
                            ),
                        }
                    )
                else:
                    can_build = False
                    missing.extend(sub.get("missing") or [])
                    missing.append(
                        {
                            "name": name,
                            "type_id": tid,
                            "missing": miss,
                            "unit": unit,
                            "reason": "input missing and sub-production blocked",
                        }
                    )
            else:
                option["status"] = "missing"
                can_build = False
                # include trait/qualifying hints if present
                if inp.get("traits"):
                    option["traits"] = inp.get("traits")
                if inp.get("qualifying_types"):
                    option["qualifying_types"] = inp.get("qualifying_types")
                missing.append(
                    {
                        "name": name,
                        "type_id": tid,
                        "missing": miss,
                        "unit": unit,
                        "traits": inp.get("traits"),
                        "qualifying_types": inp.get("qualifying_types"),
                    }
                )
        inputs_plan.append(option)
    return {
        "recipe_id": target_recipe.get("recipe_id"),
        "name": target_recipe.get("name"),
        "kind": target_recipe.get("kind"),
        "runs": runs,
        "seconds": _num(target_recipe.get("run_seconds")) * runs,
        "can_build": can_build and not missing,
        "inputs": inputs_plan,
        "missing": [m for m in missing if _num(m.get("missing")) > 0],
        "sub_steps": steps,
    }


def flatten_steps(
    plan: Row | None, out: list[Row] | None = None, seen: set[str] | None = None
) -> list[Row]:
    """Flatten nested sub_steps into an ordered execution list (deps first)."""
    if out is None:
        out = []
    if seen is None:
        seen = set()
    if not plan:
        return out
    for inp in plan.get("inputs") or []:
        prod = inp.get("producer")
        if not isinstance(prod, dict):
            continue
        sub = prod.get("plan")
        if isinstance(sub, dict):
            flatten_steps(sub, out, seen)
        key = (
            f"{prod.get('module_id')}:{prod.get('recipe_id')}:{prod.get('runs_needed')}"
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "recipe_id": prod.get("recipe_id"),
                "name": prod.get("name"),
                "kind": prod.get("kind"),
                "module_id": prod.get("module_id"),
                "facility": prod.get("facility"),
                "runs_needed": prod.get("runs_needed"),
                "seconds": prod.get("seconds"),
                "can_build_now": bool(sub.get("can_build"))
                if isinstance(sub, dict)
                else False,
                "missing": (sub.get("missing") or []) if isinstance(sub, dict) else [],
                "target_input": inp.get("name"),
            }
        )
    key = f"root:{plan.get('recipe_id')}:{plan.get('runs')}"
    if key not in seen and plan.get("recipe_id") is not None:
        seen.add(key)
        out.append(
            {
                "recipe_id": plan.get("recipe_id"),
                "name": plan.get("name"),
                "kind": plan.get("kind"),
                "module_id": (plan.get("facility") or {}).get("module_id")
                if isinstance(plan.get("facility"), dict)
                else None,
                "facility": (plan.get("facility") or {}).get("name")
                if isinstance(plan.get("facility"), dict)
                else None,
                "runs_needed": plan.get("runs"),
                "seconds": plan.get("seconds"),
                "can_build_now": bool(plan.get("can_build")),
                "missing": plan.get("missing") or [],
                "target_input": "target",
            }
        )
    return out


def plan_stock(
    target_name: str,
    keep: int,
    cargo_items: list[Row],
    modules: list[Row],
    all_recipes: list[Row],
) -> Row:
    """Compute deficit for a named item and a build plan if a recipe produces it."""
    keep = max(1, keep)
    have_qty = cargo_by_name(cargo_items).get(target_name.lower().strip(), 0.0)
    deficit = max(0.0, keep - have_qty)
    recipe = find_recipe(all_recipes, target_name)
    result: Row = {
        "target": target_name,
        "keep": keep,
        "have": have_qty,
        "deficit": deficit,
        "ready": deficit <= 0,
    }
    if recipe is None:
        result["recipe"] = None
        result["can_produce"] = False
        result["reason"] = "No recipe produces this item (or not in loaded recipes)."
        return result
    out_per_run = 0.0
    out_unit = ""
    for outp in recipe.get("outputs_per_run") or []:
        if (
            _text(outp.get("name")).lower() == target_name.lower().strip()
            or out_per_run == 0.0
        ):
            out_per_run = _num(outp.get("per_run")) or out_per_run
            out_unit = _text(outp.get("unit"))
    runs_needed = (
        int(-(-deficit // out_per_run)) if out_per_run > 0 and deficit > 0 else 0
    )
    have = cargo_index(cargo_items)
    by_output = recipe_index(all_recipes)
    plan = (
        plan_recipe(recipe, max(1, runs_needed), have, by_output, depth=2)
        if deficit > 0
        else None
    )
    steps = flatten_steps(plan) if plan else []
    result["recipe"] = {
        "recipe_id": recipe.get("recipe_id"),
        "name": recipe.get("name"),
        "kind": recipe.get("kind"),
        "facility": (recipe.get("facility") or {}).get("name"),
        "module_id": (recipe.get("facility") or {}).get("module_id"),
        "out_per_run": out_per_run,
        "out_unit": out_unit,
    }
    result["runs_needed"] = runs_needed
    result["plan"] = plan
    result["steps"] = steps
    result["can_produce"] = bool(plan.get("can_build")) if plan else True
    # Hard-blocked = missing inputs that are NOT satisfiable by a sub-step in this chain.
    blocked = [
        st
        for st in steps
        if (not st.get("can_build_now"))
        and any(not m.get("sub_recipe_id") for m in (st.get("missing") or []))
    ]
    result["can_produce_chain"] = len(blocked) == 0
    if plan and not plan.get("can_build"):
        if blocked:
            result["reason"] = "Missing inputs for production (see plan.missing)."
        else:
            result["reason"] = (
                "Inputs missing now, but producible via sub-steps (see steps in order)."
            )
    return result
