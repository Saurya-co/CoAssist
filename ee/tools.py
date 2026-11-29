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

from . import circuits, control, logic, phasor, powerflow, sim, signals, spice
from .plotter import plot_bode, plot_phasor, plot_waveform
from .schematic import render_netlist

__all__ = [
    "PHASOR_SPEC",
    "CIRCUIT_SPEC",
    "SIM_SPEC",
    "PLOTTER_SPEC",
    "SCHEMATIC_SPEC",
    "CONTROL_SPEC",
    "SIGNALS_SPEC",
    "LOGIC_SPEC",
    "POWERFLOW_SPEC",
    "SPICE_SPEC",
]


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


def _num_list(args: dict, key: str) -> list[float]:
    raw = args.get(key)
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"'{key}' must be a non-empty list of numbers")
    return [float(v) for v in raw]


def _matrix(args: dict, key: str) -> list[list[float]]:
    raw = args.get(key)
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"'{key}' must be a non-empty list of rows")
    return [[float(v) for v in row] for row in raw]


def _int(args: dict, key: str, required: bool = True) -> int | None:
    raw = args.get(key)
    if raw is None:
        if required:
            raise ValueError(f"missing required argument '{key}'")
        return None
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"argument '{key}' must be an integer, got {raw!r}") from exc


def _number_opt(args: dict, key: str, default: float) -> float:
    raw = args.get(key)
    if raw is None or raw == "":
        return default
    return _number(args, key)


def _str_list(args: dict, key: str) -> list[str]:
    raw = args.get(key)
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"'{key}' must be a non-empty list of strings")
    return [str(v) for v in raw]


def _int_list(args: dict, key: str, required: bool = True) -> list[int] | None:
    raw = args.get(key)
    if raw is None:
        if required:
            raise ValueError(f"missing required argument '{key}'")
        return None
    if not isinstance(raw, list):
        raise ValueError(f"'{key}' must be a list of integers")
    return [int(v) for v in raw]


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


# ------------------------------------------------------------------ schematic


def _schematic_handler(args: dict) -> str:
    netlist = args.get("netlist")
    if not isinstance(netlist, list) or not netlist:
        return "ERROR: netlist must be a non-empty list of drawing commands"
    output = str(args.get("output", "png")).lower()
    filename = args.get("filename") or None
    try:
        result = render_netlist(netlist, output=output, filename=filename)
    except (RuntimeError, ValueError) as exc:
        return f"ERROR: {exc}"
    return (
        f"rendered {result['element_count']} element(s) to {result['file']} "
        f"({result['output']}):\n" + _render(result["elements"])
    )


SCHEMATIC_SPEC = ToolSpec(
    name="schematic",
    description=(
        "Draw circuit schematics from a netlist description with schemdraw and "
        "save them as SVG/PNG in workspace/plots/. Each netlist entry is "
        "{\"el\": \"<element>\", \"kwargs\": {...}} (resistor, capacitor, "
        "inductor, source_v, source_i, line, ground, …) chained left-to-right, "
        "or {\"move\": \"right\"|\"left\"|\"up\"|\"down\", \"kwargs\": {...}}. "
        "schemdraw is optional; the tool reports an error if it is missing."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["render"],
                "description": "Always 'render'.",
            },
            "netlist": {
                "type": "array",
                "description": "List of drawing commands (el/move entries).",
            },
            "output": {
                "type": "string",
                "enum": ["png", "svg"],
                "description": "Output format (default png).",
            },
            "filename": {
                "type": "string",
                "description": "Output filename in workspace/plots/.",
            },
        },
        "required": ["action", "netlist"],
    },
    handler=_schematic_handler,
)


# ------------------------------------------------------------------- control


def _control_handler(args: dict) -> str:
    action = str(args.get("action", "")).lower()
    try:
        if action == "tf":
            result = control.tf_info(_num_list(args, "num"), _num_list(args, "den"))
        elif action == "ss":
            result = control.ss_info(
                _matrix(args, "A"), _matrix(args, "B"), _matrix(args, "C"),
                _matrix(args, "D"),
            )
        elif action == "margins":
            result = control.margins(_num_list(args, "num"), _num_list(args, "den"))
        elif action == "bode":
            result = control.bode(
                _num_list(args, "num"), _num_list(args, "den"),
                plot=bool(args.get("plot")),
            )
        elif action == "nyquist":
            result = control.nyquist(
                _num_list(args, "num"), _num_list(args, "den"),
                plot=bool(args.get("plot")),
            )
        elif action == "root_locus":
            result = control.root_locus(
                _num_list(args, "num"), _num_list(args, "den"),
                plot=bool(args.get("plot")),
            )
        elif action == "step":
            result = control.step_response(
                _num_list(args, "num"), _num_list(args, "den"),
                t=args.get("t"),
            )
        elif action == "lqr":
            result = control.lqr(
                _matrix(args, "A"), _matrix(args, "B"),
                _matrix(args, "Q"), _matrix(args, "R"),
            )
        else:
            return f"ERROR: unknown action '{action}'. Use: tf, ss, margins, bode, nyquist, root_locus, step, lqr"
    except RuntimeError as exc:
        return f"ERROR: {exc}"
    except ValueError as exc:
        return f"ERROR: {exc}"
    return _render(result)


CONTROL_SPEC = ToolSpec(
    name="control_tool",
    description=(
        "Linear control systems with python-control: transfer functions and "
        "state-space models (poles, zeros, dc gain, stability), Bode/Nyquist/"
        "root-locus (optional PNG plots), gain/phase margins, step response "
        "and LQR gain. python-control is optional; the tool reports an error "
        "if it is missing."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["tf", "ss", "margins", "bode", "nyquist", "root_locus", "step", "lqr"],
                "description": "Control computation to run.",
            },
            "num": {
                "type": "array",
                "items": {"type": "number"},
                "description": "Transfer-function numerator coefficients.",
            },
            "den": {
                "type": "array",
                "items": {"type": "number"},
                "description": "Transfer-function denominator coefficients.",
            },
            "A": {"type": "array", "description": "State matrix (list of rows)."},
            "B": {"type": "array", "description": "Input matrix (list of rows)."},
            "C": {"type": "array", "description": "Output matrix (list of rows)."},
            "D": {"type": "array", "description": "Feedthrough matrix (list of rows)."},
            "Q": {"type": "array", "description": "LQR state-cost matrix."},
            "R": {"type": "array", "description": "LQR input-cost matrix."},
            "t": {"type": "array", "description": "Time vector for step response."},
            "plot": {"type": "boolean", "description": "Also save a PNG plot (bode/nyquist/root_locus)."},
        },
        "required": ["action"],
    },
    handler=_control_handler,
)


# ------------------------------------------------------------------ signals


def _signals_handler(args: dict) -> str:
    action = str(args.get("action", "")).lower()
    try:
        if action == "fft":
            result = signals.fft(_num_list(args, "samples"), _number_opt(args, "fs", 1.0))
        elif action == "design_fir":
            result = signals.design_fir(
                _int(args, "numtaps"),
                _number(args, "cutoff"),
                _number(args, "fs"),
                str(args.get("window", "hann")),
            )
        elif action == "design_iir":
            result = signals.design_iir(
                str(args.get("ftype", "butter")),
                _int(args, "order"),
                _number(args, "wn"),
                _number(args, "fs"),
                str(args.get("btype", "lowpass")),
            )
        elif action == "apply_filter":
            result = signals.apply_filter(
                _num_list(args, "samples"), _num_list(args, "b"),
                _num_list(args, "a") if "a" in args else None,
            )
        elif action == "nyquist_check":
            result = signals.nyquist_check(
                _number(args, "signal_max_freq"), _number(args, "fs"),
            )
        else:
            return f"ERROR: unknown action '{action}'. Use: fft, design_fir, design_iir, apply_filter, nyquist_check"
    except RuntimeError as exc:
        return f"ERROR: {exc}"
    except ValueError as exc:
        return f"ERROR: {exc}"
    return _render(result)


SIGNALS_SPEC = ToolSpec(
    name="signals_tool",
    description=(
        "Digital signal processing with scipy: FFT spectrum, FIR/IIR filter "
        "design (firwin/butter/cheby/ellip), filtering and Nyquist sampling "
        "checks. Results are numeric arrays the model can quote directly."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["fft", "design_fir", "design_iir", "apply_filter", "nyquist_check"],
                "description": "DSP computation to run.",
            },
            "samples": {
                "type": "array",
                "items": {"type": "number"},
                "description": "Input signal samples (fft / apply_filter).",
            },
            "fs": {"type": "number", "description": "Sample rate in Hz."},
            "numtaps": {"type": "integer", "description": "FIR filter order (design_fir)."},
            "cutoff": {"type": "number", "description": "Cutoff frequency in Hz."},
            "window": {"type": "string", "description": "FIR window (default hann)."},
            "ftype": {"type": "string", "description": "IIR type: butter, cheby1, cheby2, ellip."},
            "order": {"type": "integer", "description": "Filter order."},
            "wn": {"type": "number", "description": "IIR cutoff frequency in Hz."},
            "btype": {"type": "string", "description": "Filter band: lowpass/highpass/bandpass/bandstop."},
            "b": {"type": "array", "items": {"type": "number"}, "description": "FIR numerator / IIR b coefficients."},
            "a": {"type": "array", "items": {"type": "number"}, "description": "IIR a coefficients (default [1])."},
            "signal_max_freq": {"type": "number", "description": "Signal bandwidth in Hz (nyquist_check)."},
        },
        "required": ["action"],
    },
    handler=_signals_handler,
)


# ------------------------------------------------------------------- logic


def _logic_handler(args: dict) -> str:
    action = str(args.get("action", "")).lower()
    try:
        if action == "simplify":
            result = logic.simplify(str(args.get("expression", "")), str(args.get("form", "dnf")))
        elif action == "truth_table":
            result = logic.truth_table(str(args.get("expression", "")))
        elif action == "sop":
            result = logic.sop(
                _str_list(args, "variables"),
                _int_list(args, "minterms"),
                _int_list(args, "dontcares", required=False) or [],
            )
        elif action == "pos":
            result = logic.pos(
                _str_list(args, "variables"),
                _int_list(args, "maxterms"),
                _int_list(args, "dontcares", required=False) or [],
            )
        elif action == "kmap":
            result = logic.kmap(
                _str_list(args, "variables"),
                _int_list(args, "minterms"),
                _int_list(args, "dontcares", required=False) or [],
            )
        else:
            return f"ERROR: unknown action '{action}'. Use: simplify, truth_table, sop, pos, kmap"
    except ValueError as exc:
        return f"ERROR: {exc}"
    return _render(result)


LOGIC_SPEC = ToolSpec(
    name="logic_tool",
    description=(
        "Boolean logic with sympy: truth tables, K-map-style SOP/POS "
        "minimization and Boolean simplification. sympy is a project "
        "dependency, so this tool is always available."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["simplify", "truth_table", "sop", "pos", "kmap"],
                "description": "Logic computation to run.",
            },
            "expression": {
                "type": "string",
                "description": "Boolean expression (simplify / truth_table).",
            },
            "form": {
                "type": "string",
                "enum": ["dnf", "cnf"],
                "description": "Normal form for simplify (default dnf = SOP).",
            },
            "variables": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Variable names (sop / pos / kmap).",
            },
            "minterms": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Minterm indices (sop / pos / kmap).",
            },
            "maxterms": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Maxterm indices (pos).",
            },
            "dontcares": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "Don't-care indices (sop / pos / kmap).",
            },
        },
        "required": ["action"],
    },
    handler=_logic_handler,
)


# ----------------------------------------------------------------- powerflow


def _powerflow_handler(args: dict) -> str:
    net = args.get("net")
    if not isinstance(net, dict):
        return "ERROR: net must be an object (buses, lines, loads, gens, shunts)"
    try:
        result = powerflow.run_powerflow(net)
    except RuntimeError as exc:
        return f"ERROR: {exc}"
    return _render(result)


POWERFLOW_SPEC = ToolSpec(
    name="powerflow_tool",
    description=(
        "Power-system load flow with pandapower: build a network from buses, "
        "lines, loads and generators, run runpp(), and return bus voltages and "
        "line loading. pandapower is optional; the tool reports an error if it "
        "is missing."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["run"],
                "description": "Always 'run'.",
            },
            "net": {
                "type": "object",
                "description": "Network description: {buses, lines, loads, gens, shunts}.",
            },
        },
        "required": ["action", "net"],
    },
    handler=_powerflow_handler,
)


# -------------------------------------------------------------------- spice


def _spice_handler(args: dict) -> str:
    netlist = args.get("netlist")
    if not isinstance(netlist, str) or not netlist.strip():
        return "ERROR: netlist must be a non-empty string (PySpice .cir text)"
    result = spice.ac_sweep(
        netlist,
        start_freq=_number_opt(args, "start_freq", 1.0),
        stop_freq=_number_opt(args, "stop_freq", 1e6),
        points=_int(args, "points", required=False) or 50,
        variation=str(args.get("variance", "dec")),
    )
    if "error" in result:
        return f"ERROR in spice_tool: {result['error']}" + (
            f" ({result.get('detail')})" if result.get("detail") else ""
        )
    return _render(result)


SPICE_SPEC = ToolSpec(
    name="spice_tool",
    description=(
        "AC sweep with PySpice/ngspice from a .cir netlist: frequency, "
        "magnitude and phase of the output node. Availability-gated per "
        "DECISIONS #011 — the tool reports an error (never crashes) when "
        "PySpice or ngspice is unavailable."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["ac_sweep"],
                "description": "Always 'ac_sweep'.",
            },
            "netlist": {
                "type": "string",
                "description": "PySpice circuit netlist text.",
            },
            "start_freq": {"type": "number", "description": "Start frequency in Hz."},
            "stop_freq": {"type": "number", "description": "Stop frequency in Hz."},
            "points": {"type": "integer", "description": "Number of frequency points."},
            "variance": {
                "type": "string",
                "enum": ["dec", "oct", "lin"],
                "description": "Sweep variation (default dec).",
            },
        },
        "required": ["action", "netlist"],
    },
    handler=_spice_handler,
)
