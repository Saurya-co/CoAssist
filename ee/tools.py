"""EE tool specs: phasor_tool, circuit_tool, circuit_sim, plotter.

These are plain `ToolSpec`s so they plug into the existing typed registry.
Handlers return human-readable text; every numeric result is computed, never
estimated by the model.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from core.tools.registry import ToolSpec

from . import circuits, phasor, sim
from .plotter import plot_bode, plot_phasor, plot_waveform

__all__ = ["PHASOR_SPEC", "CIRCUIT_SPEC", "SIM_SPEC", "PLOTTER_SPEC"]


def _render(obj, indent: int = 0) -> str:
    """Compact, readable rendering of nested result dicts."""
    pad = "  " * indent
    lines = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(value, dict):
                lines.append(f"{pad}{key}:")
                lines.append(_render(value, indent + 1))
            elif isinstance(value, list) and value and isinstance(value[0], dict):
                lines.append(f"{pad}{key}:")
                for item in value:
                    lines.append(f"{pad}  - " + _render(item, indent + 2).lstrip())
            else:
                lines.append(f"{pad}{key}: {value}")
    elif isinstance(obj, list):
        for item in obj:
            lines.append(f"{pad}- " + (json.dumps(item) if not isinstance(item, dict) else _render(item, indent + 1).lstrip()))
    else:
        lines.append(f"{pad}{obj}")
    return "\n".join(lines)


def _number(args: dict, key: str, default: float | None = None, required: bool = True) -> float:
    if key not in args or args[key] is None or args[key] == "":
        if required:
            raise ValueError(f"missing required argument '{key}'")
        return default  # type: ignore[return-value]
    try:
        return float(args[key])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"argument '{key}' must be a number, got {args[key]!r}") from exc


def _phasor_handler(args: dict) -> str:
    action = str(args.get("action", "")).lower()
    if action == "convert":
        if "magnitude" in args or "angle_deg" in args:
            return _render(
                phasor.polar_to_rect(
                    _number(args, "magnitude"), _number(args, "angle_deg", 0.0, required=False)
                )
            )
        return _render(
            phasor.rect_to_polar(
                _number(args, "real"), _number(args, "imag", 0.0, required=False)
            )
        )
    if action == "impedance":
        return _render(
            phasor.impedance(
                _number(args, "frequency_hz"),
                R=_number(args, "R", 0.0, required=False),
                L=_number(args, "L", 0.0, required=False),
                C=_number(args, "C", 0.0, required=False),
                topology=str(args.get("topology", "series")),
            )
        )
    if action == "power":
        return _render(phasor.complex_power(args.get("voltage"), args.get("current")))
    if action == "pf_correction":
        return _render(
            phasor.power_factor_correction(
                _number(args, "real_power_W"),
                _number(args, "pf_current"),
                _number(args, "pf_target"),
                voltage_V=_number(args, "voltage_V", None, required=False),
                frequency_hz=_number(args, "frequency_hz", None, required=False),
            )
        )
    if action == "resonance":
        return _render(
            phasor.resonance(
                R=_number(args, "R", 0.0, required=False),
                L=_number(args, "L"),
                C=_number(args, "C"),
                topology=str(args.get("topology", "series")),
            )
        )
    if action == "decibel":
        return _render(
            phasor.decibel(
                _number(args, "value"),
                _number(args, "reference", 1.0, required=False),
                str(args.get("kind", "power")),
            )
        )
    if action == "three_phase":
        return _render(
            phasor.three_phase(
                voltage_line_V=_number(args, "voltage_line_V", None, required=False),
                current_line_A=_number(args, "current_line_A", None, required=False),
                power_factor=_number(args, "power_factor", 1.0, required=False),
                topology=str(args.get("topology", "balanced")),
            )
        )
    raise ValueError(f"unknown action '{action}'")


PHASOR_SPEC = ToolSpec(
    name="phasor_tool",
    description=(
        "AC steady-state analysis: phasor conversion, R/L/C impedance, complex "
        "power (P/Q/S, power factor), power-factor correction, resonance "
        "(f0, Q, bandwidth), decibels, balanced three-phase relations. "
        "Use it for every AC calculation instead of doing complex algebra by hand."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "convert",
                    "impedance",
                    "power",
                    "pf_correction",
                    "resonance",
                    "decibel",
                    "three_phase",
                ],
            },
            "real": {"type": "number", "description": "Rectangular real part."},
            "imag": {"type": "number", "description": "Rectangular imaginary part."},
            "magnitude": {"type": "number", "description": "Polar magnitude."},
            "angle_deg": {"type": "number", "description": "Polar angle in degrees."},
            "frequency_hz": {"type": "number"},
            "R": {"type": "number", "description": "Resistance in ohm."},
            "L": {"type": "number", "description": "Inductance in H."},
            "C": {"type": "number", "description": "Capacitance in F."},
            "topology": {"type": "string", "description": "series | parallel | star | delta"},
            "voltage": {
                "type": ["number", "object", "string"],
                "description": "Phasor voltage: number, {real, imag} or {magnitude, angle_deg}.",
            },
            "current": {
                "type": ["number", "object", "string"],
                "description": "Phasor current: number, {real, imag} or {magnitude, angle_deg}.",
            },
            "real_power_W": {"type": "number"},
            "pf_current": {"type": "number"},
            "pf_target": {"type": "number"},
            "voltage_V": {"type": "number"},
            "value": {"type": "number"},
            "reference": {"type": "number"},
            "kind": {"type": "string", "description": "power | amplitude"},
            "voltage_line_V": {"type": "number"},
            "current_line_A": {"type": "number"},
            "power_factor": {"type": "number"},
        },
        "required": ["action"],
    },
    handler=_phasor_handler,
)


def _circuit_handler(args: dict) -> str:
    action = str(args.get("action", "")).lower()
    if action == "voltage_divider":
        return _render(
            circuits.voltage_divider(_number(args, "v_in"), list(args.get("resistors") or []))
        )
    if action == "current_divider":
        return _render(
            circuits.current_divider(_number(args, "i_in"), list(args.get("resistors") or []))
        )
    if action == "thevenin":
        return _render(
            circuits.thevenin_load(
                _number(args, "v_th"), _number(args, "r_th"), _number(args, "r_load")
            )
        )
    if action == "norton":
        return _render(
            circuits.norton_load(
                _number(args, "i_n"), _number(args, "r_n"), _number(args, "r_load")
            )
        )
    if action == "to_norton":
        return _render(circuits.thevenin_to_norton(_number(args, "v_th"), _number(args, "r_th")))
    if action == "to_thevenin":
        return _render(circuits.norton_to_thevenin(_number(args, "i_n"), _number(args, "r_n")))
    if action == "rc_step":
        return _render(
            circuits.rc_step_response(
                _number(args, "r_ohm"),
                _number(args, "c_F"),
                _number(args, "v_source"),
                _number(args, "t_s", 0.0, required=False),
            )
        )
    if action == "rc_time":
        return _render(
            circuits.rc_charge_time(
                _number(args, "r_ohm"),
                _number(args, "c_F"),
                _number(args, "fraction", 0.632, required=False),
            )
        )
    if action == "nodal":
        return _render(
            circuits.nodal_solve(
                list(args.get("elements") or []), str(args.get("reference", "0"))
            )
        )
    if action == "thevenin_equivalent":
        return _render(
            circuits.thevenin_equivalent(
                list(args.get("elements") or []),
                str(args.get("terminal_a")),
                str(args.get("terminal_b")),
            )
        )
    if action == "superposition":
        return _render(
            circuits.superposition(
                list(args.get("elements") or []), str(args.get("target_resistor_id"))
            )
        )
    raise ValueError(f"unknown action '{action}'")


CIRCUIT_SPEC = ToolSpec(
    name="circuit_tool",
    description=(
        "DC circuit analysis: voltage/current dividers, Thevenin/Norton "
        "conversion and load response, RC step response, exact nodal analysis "
        "of a resistive network (SymPy), Thevenin equivalent of a network, and "
        "superposition. Use it instead of hand-solving linear circuits."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": [
                    "voltage_divider",
                    "current_divider",
                    "thevenin",
                    "norton",
                    "to_norton",
                    "to_thevenin",
                    "rc_step",
                    "rc_time",
                    "nodal",
                    "thevenin_equivalent",
                    "superposition",
                ],
            },
            "v_in": {"type": "number"},
            "i_in": {"type": "number"},
            "resistors": {"type": "array", "items": {"type": "number"}},
            "v_th": {"type": "number"},
            "r_th": {"type": "number"},
            "i_n": {"type": "number"},
            "r_n": {"type": "number"},
            "r_load": {"type": "number"},
            "r_ohm": {"type": "number"},
            "c_F": {"type": "number"},
            "v_source": {"type": "number"},
            "t_s": {"type": "number"},
            "fraction": {"type": "number"},
            "elements": {
                "type": "array",
                "description": (
                    "Network elements: {'type': 'resistor'|'voltage_source'|'current_source', "
                    "'from': node, 'to': node, 'value': number, 'id': optional}. "
                    "Current source pushes current from 'from' into 'to'; "
                    "voltage source maintains V(from)-V(to)=value."
                ),
                "items": {"type": "object"},
            },
            "reference": {"type": "string", "description": "Ground node name (default '0')."},
            "terminal_a": {"type": "string"},
            "terminal_b": {"type": "string"},
            "target_resistor_id": {"type": "string"},
        },
        "required": ["action"],
    },
    handler=_circuit_handler,
)


def _trim(result: dict, max_points: int = 25) -> dict:
    """Downsample long sample lists so the summary survives tool truncation."""
    samples = result.get("samples")
    if isinstance(samples, list) and len(samples) > max_points:
        stride = max(1, len(samples) // max_points)
        trimmed = samples[::stride]
        if trimmed[-1] is not samples[-1]:
            trimmed.append(samples[-1])
        result = {**result, "samples": trimmed, "samples_note": f"downsampled from {len(samples)} points"}
    return result


def _sim_handler(args: dict) -> str:
    action = str(args.get("action", "")).lower()
    if action == "rc_step":
        return _render(
            _trim(
                sim.simulate_rc(
                    _number(args, "r_ohm"),
                    _number(args, "c_F"),
                    _number(args, "v_source"),
                    t_end_s=_number(args, "t_end_s", 5.0, required=False),
                    steps=int(_number(args, "steps", 500, required=False)),
                )
            )
        )
    if action == "rl_step":
        return _render(
            _trim(
                sim.simulate_rl(
                    _number(args, "r_ohm"),
                    _number(args, "l_H"),
                    _number(args, "v_source"),
                    t_end_s=_number(args, "t_end_s", 1.0, required=False),
                    steps=int(_number(args, "steps", 500, required=False)),
                )
            )
        )
    if action == "rlc_step":
        return _render(
            _trim(
                sim.simulate_series_rlc(
                    _number(args, "r_ohm"),
                    _number(args, "l_H"),
                    _number(args, "c_F"),
                    _number(args, "v_source"),
                    t_end_s=_number(args, "t_end_s", 0.05, required=False),
                    steps=int(_number(args, "steps", 1000, required=False)),
                )
            )
        )
    if action == "rc_steady":
        return _render(
            sim.rc_steady_state(
                _number(args, "r_ohm"),
                _number(args, "c_F"),
                _number(args, "source_amplitude", 1.0, required=False),
                _number(args, "frequency_hz"),
            )
        )
    raise ValueError(f"unknown action '{action}'")


SIM_SPEC = ToolSpec(
    name="circuit_sim",
    description=(
        "Numerical transient simulation (RK4) as a cross-check for analytic "
        "results: series RC and RL step responses, series RLC step response, "
        "and RC steady-state gain/phase. Each result reports the error against "
        "the closed-form solution, so use it to verify hand calculations."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["rc_step", "rl_step", "rlc_step", "rc_steady"]},
            "r_ohm": {"type": "number"},
            "l_H": {"type": "number"},
            "c_F": {"type": "number"},
            "v_source": {"type": "number"},
            "source_amplitude": {"type": "number"},
            "frequency_hz": {"type": "number"},
            "t_end_s": {"type": "number"},
            "steps": {"type": "integer"},
        },
        "required": ["action"],
    },
    handler=_sim_handler,
)


def _plot_path(args: dict, name: str) -> Path:
    workspace = Path(str(args.get("_workspace") or "workspace"))
    folder = workspace / "plots"
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return folder / f"{name}-{stamp}.png"


def _plotter_handler(args: dict) -> str:
    action = str(args.get("action", "")).lower()
    if action == "waveform":
        kind = str(args.get("kind", "sine"))
        result = plot_waveform(
            kind,
            _plot_path(args, f"wave-{kind}"),
            amplitude=_number(args, "amplitude", 1.0, required=False),
            frequency=_number(args, "frequency", 50.0, required=False),
            cycles=int(_number(args, "cycles", 3, required=False)),
            damping=_number(args, "damping", 5.0, required=False),
            duty=_number(args, "duty", 0.5, required=False),
            phase_deg=_number(args, "phase_deg", 0.0, required=False),
        )
        return _render(result)
    if action == "bode":
        result = plot_bode(
            _plot_path(args, "bode"),
            kind=str(args.get("kind", "rc_lowpass")),
            r_ohm=_number(args, "R", 1000.0, required=False),
            l_H=_number(args, "L", 0.1, required=False),
            c_F=_number(args, "C", 1e-6, required=False),
            f_min=_number(args, "f_min", 1.0, required=False),
            f_max=_number(args, "f_max", 1e6, required=False),
            points=int(_number(args, "points", 300, required=False)),
        )
        return _render(result)
    if action == "phasor":
        raw = args.get("phasors")
        if not isinstance(raw, list) or not raw:
            raise ValueError("'phasors' must be a non-empty array of "
                             "{'label': str, 'magnitude': number, 'angle_deg': number}")
        result = plot_phasor(_plot_path(args, "phasor"), list(raw))
        return _render(result)
    raise ValueError(f"unknown action '{action}'")


PLOTTER_SPEC = ToolSpec(
    name="plotter",
    description=(
        "Plot and save figures as PNG: periodic waveforms (sine, square, "
        "triangle, damped, rectified, three-phase), Bode magnitude/phase "
        "diagrams (RC low/high-pass, RLC impedance), and phasor diagrams. "
        "Returns the PNG path plus numeric highlights of the plot."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["waveform", "bode", "phasor"]},
            "kind": {"type": "string", "description": "waveform/bode kind."},
            "amplitude": {"type": "number"},
            "frequency": {"type": "number"},
            "cycles": {"type": "integer"},
            "damping": {"type": "number"},
            "duty": {"type": "number"},
            "phase_deg": {"type": "number"},
            "R": {"type": "number"},
            "L": {"type": "number"},
            "C": {"type": "number"},
            "f_min": {"type": "number"},
            "f_max": {"type": "number"},
            "points": {"type": "integer"},
            "phasors": {
                "type": "array",
                "items": {"type": "object"},
                "description": "[{'label': str, 'magnitude': number, 'angle_deg': number}]",
            },
        },
        "required": ["action"],
    },
    handler=_plotter_handler,
)
