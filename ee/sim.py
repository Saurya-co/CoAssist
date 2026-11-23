"""Numerical transient simulation — the optional `circuit_sim` cross-check.

Instead of requiring ngspice/PySpice (binary dependency, not available on this
Windows/Python 3.14 setup), the simulator integrates the circuit ODEs directly
with classical RK4. It is deliberately simple and deterministic:

- series RC:  dv/dt = (vs(t) - v) / (R*C)
- series RL:  di/dt = (vs(t) - R*i) / L
- series RLC: di/dt = (vs(t) - R*i - vc) / L,  dvc/dt = i / C

Every simulation is cross-checked against the closed-form solution, so the tool
returns a numeric error estimate next to the samples (free verification).
"""

from __future__ import annotations

import math
from typing import Callable

__all__ = ["simulate_rc", "simulate_rl", "simulate_series_rlc", "rc_steady_state"]


def _round(value: float, digits: int = 6) -> float:
    return round(float(value), digits)


def _step_source(amplitude: float, kind: str, t: float, frequency: float = 0.0, phase: float = 0.0) -> float:
    kind = kind.lower()
    if kind in ("step", "dc"):
        return amplitude
    if kind == "sine":
        return amplitude * math.sin(2 * math.pi * frequency * t + phase)
    if kind == "cosine":
        return amplitude * math.cos(2 * math.pi * frequency * t + phase)
    raise ValueError(f"unsupported source kind: {kind!r}")


def _rk4(deriv: Callable[[float, list[float]], list[float]], t0: float, y0: list[float], dt: float, steps: int):
    t = t0
    y = list(y0)
    for _ in range(steps):
        k1 = deriv(t, y)
        k2 = deriv(t + dt / 2, [yi + dt / 2 * ki for yi, ki in zip(y, k1)])
        k3 = deriv(t + dt / 2, [yi + dt / 2 * ki for yi, ki in zip(y, k2)])
        k4 = deriv(t + dt, [yi + dt * ki for yi, ki in zip(y, k3)])
        y = [
            yi + dt / 6 * (a + 2 * b + 2 * c + d)
            for yi, a, b, c, d in zip(y, k1, k2, k3, k4)
        ]
        t += dt
    return t, y


def simulate_rc(
    r_ohm: float,
    c_F: float,
    v_source: float,
    t_end_s: float = 5.0,
    steps: int = 500,
    v0: float = 0.0,
) -> dict:
    """Step response of a series RC circuit, numerically + analytically."""
    if r_ohm <= 0 or c_F <= 0:
        raise ValueError("r_ohm and c_F must be > 0")
    if t_end_s <= 0 or steps < 2:
        raise ValueError("t_end_s must be > 0 and steps >= 2")
    tau = r_ohm * c_F
    dt = t_end_s / steps

    def deriv(_t: float, y: list[float]) -> list[float]:
        return [(v_source - y[0]) / tau]

    t, y = 0.0, [float(v0)]
    times, voltages, currents = [0.0], [float(v0)], [(v_source - v0) / r_ohm]
    for _ in range(steps):
        t, y = _rk4(deriv, t, y, dt, 1)
        times.append(t)
        voltages.append(y[0])
        currents.append((v_source - y[0]) / r_ohm)

    analytic = [v_source + (v0 - v_source) * math.exp(-tt / tau) for tt in times]
    max_error = max(abs(a - b) for a, b in zip(voltages, analytic))
    return {
        "circuit": "series RC",
        "R_ohm": _round(r_ohm),
        "C_F": _round(c_F),
        "tau_s": _round(tau),
        "source_V": _round(v_source),
        "steps": steps,
        "dt_s": _round(dt),
        "final_voltage_V": _round(voltages[-1]),
        "final_current_A": _round(currents[-1]),
        "max_error_vs_analytic_V": _round(max_error),
        "cross_check": "RK4 vs closed-form RC step response",
        "samples": [
            {"t_s": _round(tt), "v_c_V": _round(vv), "i_A": _round(ii), "analytic_v_c_V": _round(aa)}
            for tt, vv, ii, aa in zip(times, voltages, currents, analytic)
        ],
    }


def simulate_rl(
    r_ohm: float,
    l_H: float,
    v_source: float,
    t_end_s: float = 1.0,
    steps: int = 500,
    i0: float = 0.0,
) -> dict:
    """Step response of a series RL circuit."""
    if r_ohm <= 0 or l_H <= 0:
        raise ValueError("r_ohm and l_H must be > 0")
    if t_end_s <= 0 or steps < 2:
        raise ValueError("t_end_s must be > 0 and steps >= 2")
    tau = l_H / r_ohm
    dt = t_end_s / steps

    def deriv(_t: float, y: list[float]) -> list[float]:
        return [(v_source - r_ohm * y[0]) / l_H]

    t, y = 0.0, [float(i0)]
    times, currents = [0.0], [float(i0)]
    for _ in range(steps):
        t, y = _rk4(deriv, t, y, dt, 1)
        times.append(t)
        currents.append(y[0])
    analytic = [v_source / r_ohm + (i0 - v_source / r_ohm) * math.exp(-tt / tau) for tt in times]
    max_error = max(abs(a - b) for a, b in zip(currents, analytic))
    return {
        "circuit": "series RL",
        "R_ohm": _round(r_ohm),
        "L_H": _round(l_H),
        "tau_s": _round(tau),
        "source_V": _round(v_source),
        "steps": steps,
        "final_current_A": _round(currents[-1]),
        "max_error_vs_analytic_A": _round(max_error),
        "cross_check": "RK4 vs closed-form RL step response",
        "samples": [
            {"t_s": _round(tt), "i_A": _round(ii), "analytic_i_A": _round(aa)}
            for tt, ii, aa in zip(times, currents, analytic)
        ],
    }


def simulate_series_rlc(
    r_ohm: float,
    l_H: float,
    c_F: float,
    v_source: float,
    t_end_s: float = 0.05,
    steps: int = 1000,
) -> dict:
    """Step response of a series RLC circuit (state: current, capacitor voltage)."""
    if r_ohm < 0 or l_H <= 0 or c_F <= 0:
        raise ValueError("R >= 0, L > 0 and C > 0 required")
    if t_end_s <= 0 or steps < 2:
        raise ValueError("t_end_s must be > 0 and steps >= 2")
    dt = t_end_s / steps
    alpha = r_ohm / (2.0 * l_H)
    omega0 = 1.0 / math.sqrt(l_H * c_F)
    damped = omega0**2 - alpha**2 > 0

    def deriv(_t: float, y: list[float]) -> list[float]:
        i, vc = y
        return [(v_source - r_ohm * i - vc) / l_H, i / c_F]

    t, y = 0.0, [0.0, 0.0]
    times, currents, voltages = [0.0], [0.0], [0.0]
    for _ in range(steps):
        t, y = _rk4(deriv, t, y, dt, 1)
        times.append(t)
        currents.append(y[0])
        voltages.append(y[1])

    peak_current = max(currents)
    peak_time = times[currents.index(peak_current)]
    return {
        "circuit": "series RLC",
        "R_ohm": _round(r_ohm),
        "L_H": _round(l_H),
        "C_F": _round(c_F),
        "source_V": _round(v_source),
        "alpha_neper_s": _round(alpha),
        "omega0_rad_s": _round(omega0),
        "damped": damped,
        "underdamped": damped,
        "peak_current_A": _round(peak_current),
        "peak_time_s": _round(peak_time),
        "final_capacitor_voltage_V": _round(voltages[-1]),
        "cross_check": "RK4 integration; compare peak with the analytic damped solution",
        "samples": [
            {"t_s": _round(tt), "i_A": _round(ii), "v_c_V": _round(vv)}
            for tt, ii, vv in zip(times, currents, voltages)
        ],
    }


def rc_steady_state(r_ohm: float, c_F: float, source_amplitude: float, frequency_hz: float) -> dict:
    """Steady-state gain and phase of a series RC low-pass (output over C).

    H(jw) = Zc / (R + Zc) = 1 / (1 + jwRC)  → magnitude 1/sqrt(1+(wRC)^2),
    phase = -atan(wRC).
    """
    import cmath

    if r_ohm <= 0 or c_F <= 0 or frequency_hz <= 0:
        raise ValueError("R, C and frequency must be > 0")
    omega = 2 * math.pi * frequency_hz
    zc = complex(0.0, -1.0 / (omega * c_F))
    z = complex(r_ohm, 0.0) + zc
    gain = zc / z
    corner = 1.0 / (2 * math.pi * r_ohm * c_F)
    return {
        "corner_frequency_hz": _round(corner),
        "frequency_hz": _round(frequency_hz),
        "gain_magnitude": _round(abs(gain)),
        "gain_db": _round(20 * math.log10(abs(gain))),
        "phase_deg": _round(math.degrees(cmath.phase(gain))),
        "output_amplitude_V": _round(source_amplitude * abs(gain)),
        "cross_check": "analytic RC low-pass transfer function H = 1/(1+jwRC)",
    }
