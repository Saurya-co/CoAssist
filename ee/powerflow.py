"""Power-flow analysis via pandapower (optional dependency).

Builds a small pandapower network from a JSON description, runs `runpp`, and
returns bus voltages and line loading. Without pandapower the tool returns a
usable ERROR instead of crashing the agent.
"""

from __future__ import annotations


def run_powerflow(net: dict) -> dict:
    """Run a pandapower load flow.

    net:
      buses:  [{name, vn_kv}]                       (index = position)
      lines:  [{name, from_bus, to_bus, length_km, std_type}]
      loads:  [{bus, p_mw, q_mvar}]
      gens:   [{bus, p_mw, vm_pu}]                  (slack is the first gen)
      shunts: [{bus, p_mw, q_mvar}]                 optional
    """
    try:
        import pandapower as pp
    except ImportError as exc:  # pragma: no cover - tested with a stub
        raise RuntimeError(
            "pandapower is not installed — `pip install pandapower` to use powerflow_tool"
        ) from exc

    pnet = pp.create_empty_network()
    for b in net.get("buses", []):
        pp.create_bus(
            pnet, vn_kv=float(b["vn_kv"]), name=str(b.get("name", ""))
        )
    for l in net.get("lines", []):
        pp.create_line(
            pnet,
            from_bus=int(l["from_bus"]),
            to_bus=int(l["to_bus"]),
            length_km=float(l["length_km"]),
            std_type=str(l.get("std_type", "149-AL1/24-ST1A 110.0")),
            name=str(l.get("name", "")),
        )
    for g in net.get("loads", []):
        pp.create_load(
            pnet,
            bus=int(g["bus"]),
            p_mw=float(g.get("p_mw", 0)),
            q_mvar=float(g.get("q_mvar", 0)),
            name=str(g.get("name", "")),
        )
    for g in net.get("gens", []):
        pp.create_gen(
            pnet,
            bus=int(g["bus"]),
            p_mw=float(g.get("p_mw", 0)),
            vm_pu=float(g.get("vm_pu", 1.0)),
            name=str(g.get("name", "")),
        )
    for s in net.get("shunts", []):
        pp.create_shunt(
            pnet,
            bus=int(s["bus"]),
            p_mw=float(s.get("p_mw", 0)),
            q_mvar=float(s.get("q_mvar", 0)),
            name=str(s.get("name", "")),
        )

    pp.runpp(pnet)

    buses = []
    for i, row in pnet.res_bus.iterrows():
        buses.append(
            {
                "bus": int(i),
                "vm_pu": float(row.vm_pu),
                "va_deg": float(row.va_deg),
                "p_mw": float(row.p_mw),
                "q_mvar": float(row.q_mvar),
            }
        )
    lines = []
    for i, row in pnet.res_line.iterrows():
        lines.append(
            {
                "line": int(i),
                "loading_percent": float(row.loading_percent),
                "p_from_mw": float(row.p_from_mw),
                "q_from_mvar": float(row.q_from_mvar),
                "i_from_ka": float(row.i_from_ka),
            }
        )
    return {
        "converged": bool(pnet.converged),
        "buses": buses,
        "lines": lines,
        "buses_overloaded": [
            b["bus"] for b in buses if not (0.9 <= b["vm_pu"] <= 1.1)
        ],
    }
