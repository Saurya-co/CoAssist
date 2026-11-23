"""DC/AC circuit helpers: dividers, Thevenin/Norton, nodal solver, RC transients.

The nodal solver is exact (SymPy linear algebra) and handles voltage sources as
branch-current unknowns (no supernode bookkeeping) and current sources as
injections. A 1 nS leakage to ground is added per node purely to keep singular
matrices solvable (e.g. a floating node); its effect is ~1e-9 relative.
"""

from __future__ import annotations

import math
from typing import Any

__all__ = [
    "series_parallel",
    "voltage_divider",
    "current_divider",
    "thevenin_load",
    "norton_load",
    "thevenin_to_norton",
    "norton_to_thevenin",
    "rc_step_response",
    "rc_charge_time",
    "nodal_solve",
    "thevenin_equivalent",
    "superposition",
]

_LEAK = 1  # nS to ground per node (numerical safety only)


def _round(value: float, digits: int = 6) -> float:
    return round(float(value), digits)


def series_parallel(values: list[float], topology: str = "series", kind: str = "R") -> dict:
    """Equivalent value of identical components in series or parallel."""
    vals = [float(v) for v in values]
    if not vals:
        raise ValueError("values must not be empty")
    if any(v == 0 for v in vals) and topology.lower() == "parallel":
        raise ValueError("parallel combination contains a zero value")
    topology = topology.lower()
    if topology == "series":
        total = sum(vals)
    elif topology == "parallel":
        total = 1.0 / sum(1.0 / v for v in vals)
    else:
        raise ValueError("topology must be 'series' or 'parallel'")
    return {"kind": kind, "topology": topology, "values": vals, "equivalent": _round(total)}


def voltage_divider(v_in: float, resistors: list[float]) -> dict:
    """Voltage across each series resistor."""
    vals = [float(r) for r in resistors]
    if not vals or any(r <= 0 for r in vals):
        raise ValueError("resistors must be non-empty and positive")
    total = sum(vals)
    current = float(v_in) / total
    return {
        "source_V": _round(v_in),
        "total_resistance_ohm": _round(total),
        "current_A": _round(current),
        "drops": [
            {"index": i, "resistance_ohm": _round(r), "voltage_V": _round(current * r)}
            for i, r in enumerate(vals)
        ],
    }


def current_divider(i_in: float, resistors: list[float]) -> dict:
    """Current through each parallel resistor."""
    vals = [float(r) for r in resistors]
    if not vals or any(r <= 0 for r in vals):
        raise ValueError("resistors must be non-empty and positive")
    voltage = float(i_in) * (1.0 / sum(1.0 / r for r in vals))
    return {
        "source_A": _round(i_in),
        "equivalent_resistance_ohm": _round(1.0 / sum(1.0 / r for r in vals)),
        "voltage_V": _round(voltage),
        "branches": [
            {"index": i, "resistance_ohm": _round(r), "current_A": _round(voltage / r)}
            for i, r in enumerate(vals)
        ],
    }


def thevenin_load(v_th: float, r_th: float, r_load: float) -> dict:
    """Load current/voltage/power for a Thevenin source."""
    if r_th <= 0 or r_load <= 0:
        raise ValueError("r_th and r_load must be > 0")
    current = float(v_th) / (float(r_th) + float(r_load))
    v_load = current * float(r_load)
    return {
        "v_th_V": _round(v_th),
        "r_th_ohm": _round(r_th),
        "r_load_ohm": _round(r_load),
        "load_current_A": _round(current),
        "load_voltage_V": _round(v_load),
        "load_power_W": _round(v_load * current),
        "max_power_W": _round(float(v_th) ** 2 / (4.0 * float(r_th))),
    }


def norton_load(i_n: float, r_n: float, r_load: float) -> dict:
    """Load current/voltage/power for a Norton source."""
    if r_n <= 0 or r_load <= 0:
        raise ValueError("r_n and r_load must be > 0")
    voltage = float(i_n) * (float(r_n) * float(r_load) / (float(r_n) + float(r_load)))
    return {
        "i_n_A": _round(i_n),
        "r_n_ohm": _round(r_n),
        "r_load_ohm": _round(r_load),
        "load_voltage_V": _round(voltage),
        "load_current_A": _round(voltage / float(r_load)),
        "load_power_W": _round(voltage * voltage / float(r_load)),
    }


def thevenin_to_norton(v_th: float, r_th: float) -> dict:
    if r_th <= 0:
        raise ValueError("r_th must be > 0")
    return {"v_th_V": _round(v_th), "r_th_ohm": _round(r_th), "i_n_A": _round(float(v_th) / float(r_th)), "r_n_ohm": _round(r_th)}


def norton_to_thevenin(i_n: float, r_n: float) -> dict:
    if r_n <= 0:
        raise ValueError("r_n must be > 0")
    return {"i_n_A": _round(i_n), "r_n_ohm": _round(r_n), "v_th_V": _round(float(i_n) * float(r_n)), "r_th_ohm": _round(r_n)}


def rc_step_response(r_ohm: float, c_F: float, v_source: float, t_s: float) -> dict:
    """Step response of a series RC circuit (charging from 0 V)."""
    if r_ohm <= 0 or c_F <= 0:
        raise ValueError("r_ohm and c_F must be > 0")
    tau = float(r_ohm) * float(c_F)
    t = float(t_s)
    if t < 0:
        raise ValueError("t_s must be >= 0")
    vc = float(v_source) * (1.0 - math.exp(-t / tau))
    current = float(v_source) / float(r_ohm) * math.exp(-t / tau)
    return {
        "time_constant_s": _round(tau),
        "time_s": _round(t),
        "capacitor_voltage_V": _round(vc),
        "source_current_A": _round(current),
        "final_voltage_V": _round(v_source),
        "percent_of_final": _round(100.0 * (1.0 - math.exp(-t / tau))),
    }


def rc_charge_time(r_ohm: float, c_F: float, fraction: float = 0.632) -> dict:
    """Time to reach a fraction of the final value in an RC step response."""
    if r_ohm <= 0 or c_F <= 0:
        raise ValueError("r_ohm and c_F must be > 0")
    frac = float(fraction)
    if not (0 < frac < 1):
        raise ValueError("fraction must be in (0, 1)")
    tau = float(r_ohm) * float(c_F)
    t = -tau * math.log(1.0 - frac)
    return {
        "fraction": _round(frac),
        "time_constant_s": _round(tau),
        "time_s": _round(t),
        "time_constants": _round(t / tau),
    }


# --------------------------------------------------------------------- nodal


def _normalize_elements(elements: list[dict]) -> list[dict]:
    out = []
    for i, el in enumerate(elements):
        kind = str(el.get("type", "")).lower()
        if kind not in ("resistor", "voltage_source", "current_source"):
            raise ValueError(f"unsupported element type: {el.get('type')!r}")
        node_a = str(el.get("from"))
        node_b = str(el.get("to"))
        out.append(
            {
                "type": kind,
                "from": node_a,
                "to": node_b,
                "value": float(el.get("value", 0.0)),
                "id": str(el.get("id") or f"{kind}_{i}"),
            }
        )
    return out


def nodal_solve(elements: list[dict], reference: str = "0") -> dict:
    """Solve a linear resistive network by nodal analysis.

    elements: {"type": "resistor"|"voltage_source"|"current_source",
               "from": node, "to": node, "value": number, "id": optional}
    Convention: a current source pushes current from `from` into `to`; a
    voltage source maintains V(from) - V(to) = value.
    """
    import sympy as sp

    els = _normalize_elements(elements)
    nodes = sorted(({e["from"] for e in els} | {e["to"] for e in els}) - {reference})

    v_sym = {n: sp.Symbol(f"V_{n}", real=True) for n in nodes}
    src_sym = {e["id"]: sp.Symbol(f"I_{e['id']}", real=True) for e in els if e["type"] == "voltage_source"}

    def v_of(node: str):
        return v_sym.get(node, sp.Integer(0))

    equations = []
    for node in nodes:
        expr = sp.Integer(0)
        for e in els:
            a, b, val = e["from"], e["to"], e["value"]
            if e["type"] == "resistor":
                if a == node:
                    expr += (v_of(a) - v_of(b)) / sp.Float(val)
                elif b == node:
                    expr += (v_of(b) - v_of(a)) / sp.Float(val)
            elif e["type"] == "current_source":
                # current flows from `from` to `to`: leaves `from`, enters `to`
                if a == node:
                    expr += sp.Float(val)
                elif b == node:
                    expr -= sp.Float(val)
            elif e["type"] == "voltage_source":
                if a == node:
                    expr += src_sym[e["id"]]
                elif b == node:
                    expr -= src_sym[e["id"]]
        expr += sp.Rational(1, 10**9) * v_of(node)  # numerical leakage
        equations.append(sp.Eq(expr, 0))

    for e in els:
        if e["type"] == "voltage_source":
            equations.append(sp.Eq(v_of(e["from"]) - v_of(e["to"]), sp.Float(e["value"])))

    unknowns = list(v_sym.values()) + list(src_sym.values())
    if not unknowns:
        raise ValueError("network has no unknown nodes")

    solution = sp.solve(equations, unknowns, dict=True)
    if not solution:
        raise ValueError("network has no unique solution (check for floating nodes/loops)")
    sol = solution[0]

    node_voltages = {
        n: _round(float(sp.N(sol.get(v_sym[n], 0)))) for n in nodes
    }
    source_currents = {}
    for e in els:
        if e["type"] == "voltage_source":
            # The KCL symbol is the current flowing *into* the source at its
            # 'from' terminal, so the delivered current is its negation.
            source_currents[e["id"]] = {
                "from": e["from"],
                "to": e["to"],
                "value_V": _round(e["value"]),
                "current_out_of_from_A": _round(
                    -float(sp.N(sol.get(src_sym[e["id"]], 0)))
                ),
            }
    resistor_currents = []
    for e in els:
        if e["type"] == "resistor":
            vab = float(sp.N(sol.get(v_of(e["from"]), 0))) - float(sp.N(sol.get(v_of(e["to"]), 0)))
            resistor_currents.append(
                {
                    "id": e["id"],
                    "from": e["from"],
                    "to": e["to"],
                    "resistance_ohm": _round(e["value"]),
                    "current_A": _round(vab / e["value"]),
                    "voltage_V": _round(vab),
                }
            )
    return {
        "reference_node": reference,
        "node_voltages_V": node_voltages,
        "source_currents_A": source_currents,
        "resistor_currents": resistor_currents,
        "convention": (
            "node voltages are relative to the reference node; a voltage_source "
            "maintains V(from) - V(to) = value_V, so 'from' is its positive "
            "terminal; current_out_of_from_A is positive when the source "
            "delivers current out of that terminal; a current_source pushes "
            "current from 'from' into 'to'; resistor current_A is positive from "
            "'from' to 'to'"
        ),
    }


def _zero_sources(elements: list[dict], keep_id: str | None) -> list[dict]:
    out = []
    for el in elements:
        if el["type"] == "voltage_source":
            if keep_id is not None and el.get("id") == keep_id:
                out.append(el)
            else:
                out.append({**el, "value": 0.0})  # short circuit
        elif el["type"] == "current_source":
            if keep_id is not None and el.get("id") == keep_id:
                out.append(el)
            # otherwise: open circuit -> element removed
        else:
            out.append(el)
    return out


def thevenin_equivalent(elements: list[dict], terminal_a: str, terminal_b: str) -> dict:
    """Thevenin equivalent seen between two terminals (linear network)."""
    els = _normalize_elements(elements)
    all_nodes = {e["from"] for e in els} | {e["to"] for e in els}
    for terminal in (terminal_a, terminal_b):
        if terminal not in all_nodes:
            raise ValueError(f"terminal '{terminal}' is not part of the network")
    open_circuit = nodal_solve(els)
    va = open_circuit["node_voltages_V"].get(terminal_a, 0.0)
    vb = open_circuit["node_voltages_V"].get(terminal_b, 0.0)
    v_th = va - vb

    # R_th via V_oc / I_sc (both with the sources active), shorting the terminals.
    shorted = els + [
        {
            "type": "voltage_source",
            "from": terminal_a,
            "to": terminal_b,
            "value": 0.0,
            "id": "short",
        }
    ]
    short_solve = nodal_solve(shorted)
    # Branch current through the short, from terminal_a to terminal_b. The
    # reported source current is the current *delivered out* of the 'from'
    # terminal, so the through-source current is its negation.
    i_sc = -short_solve["source_currents_A"].get("short", {}).get("current_out_of_from_A", 0.0)
    r_th = (v_th / i_sc) if i_sc else float("inf")

    # Cross-check with the deactivated-source method: R_th seen at the terminals.
    zeroed = _zero_sources(els, None)
    try:
        deactivated = nodal_solve(zeroed)
        v_deactivated = deactivated["node_voltages_V"].get(terminal_a, 0.0) - deactivated[
            "node_voltages_V"
        ].get(terminal_b, 0.0)
    except ValueError:
        v_deactivated = None
    test = zeroed + [
        {
            "type": "voltage_source",
            "from": terminal_a,
            "to": terminal_b,
            "value": 1.0,
            "id": "test",
        }
    ]
    try:
        test_solve = nodal_solve(test)
        i_test = -test_solve["source_currents_A"].get("test", {}).get("current_out_of_from_A", 0.0)
        r_test = abs(1.0 / i_test) if i_test else None
    except ValueError:
        r_test = None

    return {
        "terminals": [terminal_a, terminal_b],
        "v_th_V": _round(v_th),
        "r_th_ohm": _round(r_th) if math.isfinite(r_th) else "inf",
        "i_sc_A": _round(i_sc),
        "r_th_test_source_ohm": _round(r_test) if r_test else None,
        "v_th_deactivated_V": _round(v_deactivated) if v_deactivated is not None else None,
        "open_circuit_node_voltages_V": open_circuit["node_voltages_V"],
        "convention": (
            "v_th_V is the open-circuit voltage V(terminal_a) - V(terminal_b); "
            "i_sc_A is the short-circuit current flowing from terminal_a to "
            "terminal_b through the short"
        ),
    }


def superposition(elements: list[dict], target_resistor_id: str) -> dict:
    """Per-source current through a target resistor (sources act one at a time)."""
    els = _normalize_elements(elements)
    sources = [e for e in els if e["type"] in ("voltage_source", "current_source")]
    if not sources:
        raise ValueError("network has no sources")
    contributions = []
    total = 0.0
    target_terminals = None
    for src in sources:
        active = _zero_sources(els, src["id"])
        result = nodal_solve(active)
        current = 0.0
        for r in result["resistor_currents"]:
            if r["id"] == target_resistor_id:
                current = r["current_A"]
                target_terminals = {"from": r["from"], "to": r["to"]}
                break
        contributions.append({"source_id": src["id"], "source_type": src["type"], "current_A": _round(current)})
        total += current
    return {
        "target_resistor": target_resistor_id,
        "contributions": contributions,
        "total_current_A": _round(total),
        "method": "superposition (one source active at a time)",
        "convention": (
            "current_A is positive from 'from' to 'to' of the target resistor; "
            "a voltage_source maintains V(from) - V(to) = value"
        ),
        "target_terminals": target_terminals,
    }
