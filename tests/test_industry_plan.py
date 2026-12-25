"""Tests for industry planning (plan_stock / flatten_steps)."""

# pyright: basic

from quartermaster.industry_plan import flatten_steps, plan_stock


def _recipe(
    rid,
    name,
    out_tid,
    out_name,
    out_per_run,
    inputs,
    *,
    kind="manufacture",
    module_id=10,
    facility="Assembler",
    run_seconds=60,
):
    return {
        "recipe_id": rid,
        "name": name,
        "kind": kind,
        "run_seconds": run_seconds,
        "facility": {"module_id": module_id, "name": facility},
        "outputs_per_run": [
            {"type_id": out_tid, "name": out_name, "per_run": out_per_run, "unit": "u"}
        ],
        "inputs_per_run": inputs,
    }


def _inp(tid, name, per_run, unit="u"):
    return {"type_id": tid, "name": name, "per_run": per_run, "unit": unit}


def _cargo(tid, name, qty):
    return {"type_id": tid, "type_name": name, "quantity": qty}


def test_plan_stock_target_already_in_stock():
    cargo = [_cargo(100, "Widget", 5)]
    recipe = _recipe(1, "Make Widget", 100, "Widget", 1, [_inp(200, "Ore", 2)])
    result = plan_stock("Widget", 3, cargo, [], [recipe])

    assert result["ready"] is True
    assert result["deficit"] == 0
    assert result["can_produce"] is True
    assert result["plan"] is None
    assert result["steps"] == []
    assert flatten_steps(result["plan"]) == []


def test_plan_stock_missing_input_no_recipe():
    # Target recipe exists, but required input is missing and has no producer recipe.
    target = _recipe(1, "Make Widget", 100, "Widget", 1, [_inp(200, "Ore", 2)])
    cargo = []  # no ore, no widget
    result = plan_stock("Widget", 1, cargo, [], [target])

    assert result["ready"] is False
    assert result["deficit"] == 1
    assert result["can_produce"] is False
    assert result["recipe"]["recipe_id"] == 1
    assert result["plan"] is not None
    assert result["plan"]["can_build"] is False
    missing_names = {m["name"] for m in result["plan"]["missing"]}
    assert "Ore" in missing_names


def test_plan_stock_missing_but_recipe_exists_and_inputs_covered():
    target = _recipe(1, "Make Widget", 100, "Widget", 1, [_inp(200, "Ore", 2)])
    cargo = [_cargo(200, "Ore", 10)]
    result = plan_stock("Widget", 2, cargo, [], [target])

    assert result["ready"] is False
    assert result["deficit"] == 2
    assert result["can_produce"] is True
    assert result["plan"]["can_build"] is True
    assert result["runs_needed"] == 2

    steps = result["steps"]
    assert len(steps) >= 1
    # steps includes the target/root step
    assert any(
        s.get("recipe_id") == 1 and s.get("target_input") == "target" for s in steps
    )
    target_step = [s for s in steps if s.get("target_input") == "target"][0]
    assert target_step["can_build_now"] is True
    assert target_step["runs_needed"] == 2


def test_plan_stock_substep_needed_order_and_chain_buildable():
    # Widget needs Component; Component can be built from Ore (available).
    component = _recipe(
        2,
        "Make Component",
        200,
        "Component",
        1,
        [_inp(300, "Ore", 1)],
        module_id=20,
        facility="Smelter",
    )
    widget = _recipe(
        1,
        "Make Widget",
        100,
        "Widget",
        1,
        [_inp(200, "Component", 2)],
        module_id=10,
        facility="Assembler",
    )
    cargo = [_cargo(300, "Ore", 10)]  # ore covers component, but no component/widget

    result = plan_stock("Widget", 1, cargo, [], [component, widget])

    assert result["ready"] is False
    # Parent is not buildable right now (needs sub-step first).
    assert result["can_produce"] is False
    # But the chain is producible because the sub-step is buildable.
    assert result["can_produce_chain"] is True

    steps = result["steps"]
    recipe_ids = [s.get("recipe_id") for s in steps]
    # deps before target: component (2) must appear before widget (1)
    assert 2 in recipe_ids
    assert 1 in recipe_ids
    assert recipe_ids.index(2) < recipe_ids.index(1)

    component_steps = [s for s in steps if s.get("recipe_id") == 2]
    target_steps = [
        s
        for s in steps
        if s.get("recipe_id") == 1 and s.get("target_input") == "target"
    ]
    assert component_steps, "expected component sub-step"
    assert target_steps, "expected target step"
    assert any(s.get("can_build_now") is True for s in component_steps)
    assert target_steps[0]["can_build_now"] is False
