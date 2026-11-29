"""Circuit schematics from netlist descriptions via schemdraw.

Renders a netlist (a list of drawing commands) to SVG/PNG inside the
workspace, the same way `plotter` emits plots. Returns the output path plus a
compact element summary so the answer can reference the drawing by file.

schemdraw is an optional dependency — without it the tool returns a usable
ERROR instead of crashing the agent.
"""

from __future__ import annotations

from pathlib import Path

try:  # optional dependency
    import schemdraw
    from schemdraw import elements as schel
except ImportError:  # pragma: no cover - tested with a stub
    schemdraw = None
    schel = None

# schemdraw element class name -> class (subset, extensible).
_ELEMENTS = {
    "resistor": "Resistor",
    "capacitor": "Capacitor",
    "inductor": "Inductor",
    "source_v": "SourceV",
    "source_i": "SourceI",
    "battery": "Battery",
    "line": "Line",
    "ground": "Ground",
    "node": "Node",
    "dot": "Dot",
    "open": "Open",
    "short": "Short",
    "antiresistor": "Resistor",
    "generic": "Element",
}


def _el_class(name: str):
    if schel is None:
        raise RuntimeError("schemdraw is not installed — `pip install schemdraw`")
    cls_name = _ELEMENTS.get(name.lower(), name)
    cls = getattr(schel, cls_name, None)
    if cls is None:
        raise ValueError(f"unknown schemdraw element {name!r}")
    return cls


def render_netlist(
    netlist: list[dict],
    *,
    output: str = "png",
    filename: str | None = None,
    unit: float = 2.0,
) -> dict:
    """Render a netlist to a file.

    Each netlist entry is either:
      {"el": "<element>", "kwargs": {...}}   add element at current cursor
      {"move": "right"|"left"|"up"|"down", "kwargs": {...}}  move cursor
    Elements are chained left-to-right by default (schemdraw's "here" cursor),
    so a simple series circuit is just a list of two-terminal elements.
    """
    if schemdraw is None:
        raise RuntimeError(
            "schemdraw is not installed — `pip install schemdraw` to use schematic"
        )
    output = (output or "png").lower()
    if output not in ("png", "svg"):
        raise ValueError("output must be 'png' or 'svg'")

    d = schemdraw.Drawing(unit=unit)
    summary: list[dict] = []
    for entry in netlist:
        if not isinstance(entry, dict):
            raise ValueError("each netlist entry must be an object")
        el_name = entry.get("el")
        move = entry.get("move")
        kwargs = dict(entry.get("kwargs") or {})
        if el_name:
            cls = _el_class(el_name)
            el = cls(**kwargs)
            d.add(el)
            summary.append({"element": el_name, "kwargs": kwargs})
        elif move:
            direction = str(move).lower()
            if direction not in ("right", "left", "up", "down"):
                raise ValueError(f"invalid move direction {move!r}")
            d.move(direction, **kwargs)
            summary.append({"move": direction, "kwargs": kwargs})
        else:
            raise ValueError("each netlist entry needs 'el' or 'move'")

    plots_dir = Path.cwd() / "workspace" / "plots"
    plots_dir.mkdir(parents=True, exist_ok=True)
    if filename is None:
        filename = f"circuit.{output}"
    out_path = plots_dir / filename
    if output == "svg":
        d.save(str(out_path))
    else:
        d.save(str(out_path), dpi=150)

    return {
        "file": str(out_path),
        "output": output,
        "elements": summary,
        "element_count": len(summary),
    }
