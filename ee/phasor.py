"""AC steady-state analysis: phasors, impedance, complex power, resonance.

Pure Python complex arithmetic (no numpy) so every result is exact to double
precision and cheap to verify. All functions return plain dicts so they can be
serialized into tool output.

Conventions
-----------
- impedances: Z = R + jX (ohm), phasors as magnitude + angle in degrees
- complex power: S = V * conj(I) = P + jQ  (VA), Q > 0 is inductive (lagging)
"""

from __future__ import annotations

import cmath
import math
from typing import Any

__all__ = [
    "rect_to_polar",
    "polar_to_rect",
    "impedance",
    "complex_power",
    "power_factor_correction",
    "resonance",
    "decibel",
    "three_phase",
]


def _round(value: float, digits: int = 6) -> float:
    return round(float(value), digits)


def _as_complex(value: Any) -> complex:
    """Accept a number, {real, imag}, {magnitude, angle_deg} or a string."""
    if isinstance(value, complex):
        return value
    if isinstance(value, (int, float)):
        return complex(float(value), 0.0)
    if isinstance(value, str):
        text = value.strip().replace("∠", " ").replace("j", " ")
        parts = text.split()
        if len(parts) == 1:
            return complex(float(parts[0]), 0.0)
        return complex(float(parts[0]), float(parts[1]))
    if isinstance(value, dict):
        if "real" in value or "imag" in value:
            return complex(float(value.get("real", 0.0)), float(value.get("imag", 0.0)))
        if "magnitude" in value or "angle_deg" in value:
            mag = float(value.get("magnitude", 0.0))
            ang = math.radians(float(value.get("angle_deg", value.get("angle", 0.0))))
            return complex(mag * math.cos(ang), mag * math.sin(ang))
    raise ValueError(f"cannot interpret phasor value: {value!r}")


def _polar(z: complex) -> dict:
    return {
        "magnitude": _round(abs(z)),
        "angle_deg": _round(math.degrees(cmath.phase(z))),
    }


def _rect(z: complex) -> dict:
    return {"real": _round(z.real), "imag": _round(z.imag)}


def rect_to_polar(real: float, imag: float = 0.0) -> dict:
    """Rectangular -> polar (magnitude, angle in degrees)."""
    z = complex(float(real), float(imag))
    return {**_polar(z), "rectangular": _rect(z)}


def polar_to_rect(magnitude: float, angle_deg: float) -> dict:
    """Polar -> rectangular (real, imag)."""
    ang = math.radians(float(angle_deg))
    z = complex(float(magnitude) * math.cos(ang), float(magnitude) * math.sin(ang))
    return {**_rect(z), "polar": _polar(z)}


def impedance(
    frequency_hz: float,
    R: float = 0.0,
    L: float = 0.0,
    C: float = 0.0,
    topology: str = "series",
) -> dict:
    """Impedance of an R/L/C network at a given frequency.

    topology: "series" (Z = R + jwL + 1/jwC) or "parallel"
    (admittances add). Absent components are treated as open circuits.
    """
    f = float(frequency_hz)
    if f <= 0:
        raise ValueError("frequency_hz must be > 0")
    if R <= 0 and L <= 0 and C <= 0:
        raise ValueError("at least one of R, L, C must be positive")
    topology = topology.lower()
    if topology not in ("series", "parallel"):
        raise ValueError("topology must be 'series' or 'parallel'")

    omega = 2.0 * math.pi * f
    zr = complex(float(R), 0.0)
    zl = complex(0.0, omega * float(L)) if L > 0 else None
    zc = complex(0.0, -1.0 / (omega * float(C))) if C > 0 else None

    if topology == "series":
        total = zr + (zl or 0) + (zc or 0)
    else:
        y = 0j
        for z in (zr, zl, zc):
            if z is not None and z != 0:
                y += 1.0 / z
        total = 1.0 / y if y != 0 else complex(float("inf"), 0.0)

    result = {
        "frequency_hz": _round(f),
        "topology": topology,
        "omega_rad_s": _round(omega),
        "components": {
            "R": {"impedance_ohm": _round(zr.real), "angle_deg": 0.0},
            "L": (
                {"impedance_ohm": _round(abs(zl)), "angle_deg": 90.0, "reactance_ohm": _round(zl.imag)}
                if zl
                else None
            ),
            "C": (
                {"impedance_ohm": _round(abs(zc)), "angle_deg": -90.0, "reactance_ohm": _round(zc.imag)}
                if zc
                else None
            ),
        },
        "total_impedance_ohm": _rect(total),
        "total_impedance_polar": _polar(total),
    }
    if total not in (0, complex(float("inf"), 0)):
        result["admittance_s"] = _rect(1.0 / total)
    return result


def complex_power(voltage: Any, current: Any) -> dict:
    """Complex power S = V * conj(I) = P + jQ (VA)."""
    v = _as_complex(voltage)
    i = _as_complex(current)
    s = v * i.conjugate()
    magnitude = abs(s)
    pf = (s.real / magnitude) if magnitude else 0.0
    angle = math.degrees(cmath.phase(s)) if magnitude else 0.0
    return {
        "voltage_V": _polar(v),
        "current_A": _polar(i),
        "real_power_W": _round(s.real),
        "reactive_power_var": _round(s.imag),
        "apparent_power_VA": _round(magnitude),
        "power_factor": _round(pf),
        "power_factor_angle_deg": _round(angle),
        "nature": "inductive (lagging)" if s.imag > 0 else ("capacitive (leading)" if s.imag < 0 else "unity"),
    }


def power_factor_correction(
    real_power_W: float,
    pf_current: float,
    pf_target: float,
    voltage_V: float | None = None,
    frequency_hz: float | None = None,
) -> dict:
    """Capacitor needed to move a load from pf_current to pf_target."""
    p = float(real_power_W)
    if p <= 0:
        raise ValueError("real_power_W must be > 0")
    if not (0 < float(pf_current) <= 1) or not (0 < float(pf_target) <= 1):
        raise ValueError("power factors must be in (0, 1]")
    if pf_target < pf_current:
        raise ValueError("pf_target must be >= pf_current")
    tan1 = math.tan(math.acos(pf_current))
    tan2 = math.tan(math.acos(pf_target))
    qc = p * (tan1 - tan2)  # var, capacitive
    out = {
        "real_power_W": _round(p),
        "pf_current": _round(pf_current),
        "pf_target": _round(pf_target),
        "required_reactive_power_var": _round(qc),
        "capacitor_reactive_power_var": _round(qc),
    }
    if voltage_V and frequency_hz:
        v = float(voltage_V)
        omega = 2 * math.pi * float(frequency_hz)
        if v <= 0 or omega <= 0:
            raise ValueError("voltage_V and frequency_hz must be > 0")
        out["capacitance_F"] = _round(qc / (omega * v * v))
    return out


def resonance(R: float = 0.0, L: float = 0.0, C: float = 0.0, topology: str = "series") -> dict:
    """Resonant frequency, quality factor and bandwidth of an RLC network."""
    if L <= 0 or C <= 0:
        raise ValueError("both L and C must be > 0")
    topology = topology.lower()
    if topology not in ("series", "parallel"):
        raise ValueError("topology must be 'series' or 'parallel'")
    f0 = 1.0 / (2.0 * math.pi * math.sqrt(L * C))
    omega0 = 2.0 * math.pi * f0
    if topology == "series":
        q = (1.0 / R) * math.sqrt(L / C) if R > 0 else float("inf")
        bandwidth = R / (2.0 * math.pi * L) if R > 0 else 0.0
    else:
        q = R * math.sqrt(C / L) if R > 0 else float("inf")
        bandwidth = 1.0 / (2.0 * math.pi * R * C) if R > 0 else 0.0
    return {
        "topology": topology,
        "resonant_frequency_hz": _round(f0),
        "resonant_angular_freq_rad_s": _round(omega0),
        "quality_factor": _round(q) if math.isfinite(q) else "inf",
        "bandwidth_hz": _round(bandwidth),
        "R_ohm": _round(R),
        "L_H": _round(L),
        "C_F": _round(C),
    }


def decibel(value: float, reference: float = 1.0, kind: str = "power") -> dict:
    """Convert a ratio to decibels (power: 10log10, amplitude: 20log10)."""
    v = float(value)
    ref = float(reference)
    if ref <= 0:
        raise ValueError("reference must be > 0")
    kind = kind.lower()
    if kind == "power":
        db = 10.0 * math.log10(v / ref)
    elif kind in ("amplitude", "voltage", "current"):
        db = 20.0 * math.log10(abs(v) / ref)
    else:
        raise ValueError("kind must be 'power' or 'amplitude'")
    return {"value": _round(v), "reference": _round(ref), "kind": kind, "decibels": _round(db)}


def three_phase(
    voltage_line_V: float | None = None,
    current_line_A: float | None = None,
    power_factor: float = 1.0,
    topology: str = "balanced",
) -> dict:
    """Balanced three-phase relations and total power.

    topology: "star" (Y) or "delta" (D). For a star load V_phase = V_line/√3 and
    I_line = I_phase; for a delta load V_phase = V_line and I_line = √3·I_phase.
    """
    topology = topology.lower()
    if topology in ("y", "star"):
        topology = "star"
    elif topology in ("d", "delta"):
        topology = "delta"
    else:
        raise ValueError("topology must be 'star' or 'delta'")
    if voltage_line_V is None and current_line_A is None:
        raise ValueError("provide voltage_line_V and/or current_line_A")
    pf = float(power_factor)
    if not (0 < pf <= 1):
        raise ValueError("power_factor must be in (0, 1]")

    vl = float(voltage_line_V) if voltage_line_V is not None else None
    il = float(current_line_A) if current_line_A is not None else None
    if topology == "star":
        v_phase = vl / math.sqrt(3) if vl else None
        i_phase = il if il else None
    else:
        v_phase = vl if vl else None
        i_phase = il / math.sqrt(3) if il else None

    out = {
        "topology": topology,
        "voltage_line_V": _round(vl) if vl is not None else None,
        "voltage_phase_V": _round(v_phase) if v_phase is not None else None,
        "current_line_A": _round(il) if il is not None else None,
        "current_phase_A": _round(i_phase) if i_phase is not None else None,
        "power_factor": _round(pf),
    }
    if vl is not None and il is not None:
        s = math.sqrt(3) * vl * il
        out["apparent_power_VA"] = _round(s)
        out["real_power_W"] = _round(s * pf)
        out["reactive_power_var"] = _round(s * math.sqrt(max(0.0, 1 - pf * pf)))
    return out
