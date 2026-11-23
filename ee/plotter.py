"""Matplotlib plotting for waveforms, Bode diagrams and phasor diagrams.

Uses the Agg backend (no GUI needed, safe on headless/Windows terminals) and
writes PNGs into the agent workspace. The tool returns the file path plus a
numeric summary, so the answer can quote real values instead of describing a
picture.
"""

from __future__ import annotations

import cmath
import math
from pathlib import Path

__all__ = ["plot_waveform", "plot_bode", "plot_phasor"]


def _plt():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


def _prepare(out_path: Path) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    return out_path


def plot_waveform(
    kind: str,
    out_path: Path,
    *,
    amplitude: float = 1.0,
    frequency: float = 50.0,
    cycles: int = 3,
    damping: float = 5.0,
    duty: float = 0.5,
    phase_deg: float = 0.0,
) -> dict:
    """Plot a periodic waveform. kind: sine|square|triangle|damped_sine|rectified|three_phase."""
    plt = _plt()
    kind = kind.lower()
    freq = float(frequency)
    if freq <= 0:
        raise ValueError("frequency must be > 0")
    period = 1.0 / freq
    t_end = period * max(1, int(cycles))
    steps = 600
    t = [t_end * i / steps for i in range(steps + 1)]
    amp = float(amplitude)

    if kind == "sine":
        y = [amp * math.sin(2 * math.pi * freq * tt + math.radians(phase_deg)) for tt in t]
    elif kind == "square":
        y = [
            amp
            * (1.0 if ((tt % period) / period) < duty else -1.0)
            for tt in t
        ]
    elif kind == "triangle":
        y = []
        for tt in t:
            frac = (tt % period) / period
            y.append(amp * (4 * frac - 1) if frac < 0.5 else amp * (3 - 4 * frac))
    elif kind == "damped_sine":
        alpha = float(damping)
        y = [
            amp * math.exp(-alpha * tt) * math.sin(2 * math.pi * freq * tt + math.radians(phase_deg))
            for tt in t
        ]
    elif kind == "rectified":
        y = [abs(amp * math.sin(2 * math.pi * freq * tt + math.radians(phase_deg))) for tt in t]
    elif kind == "three_phase":
        y = []
        for tt in t:
            base = amp * math.sin(2 * math.pi * freq * tt + math.radians(phase_deg))
            y.append(base)
        y2 = [amp * math.sin(2 * math.pi * freq * tt + math.radians(phase_deg + 120)) for tt in t]
        y3 = [amp * math.sin(2 * math.pi * freq * tt + math.radians(phase_deg - 120)) for tt in t]
    else:
        raise ValueError(f"unsupported waveform kind: {kind!r}")

    out_path = _prepare(out_path)
    fig, ax = plt.subplots(figsize=(8, 4))
    if kind == "three_phase":
        ax.plot(t, y, label="phase A")
        ax.plot(t, y2, label="phase B")
        ax.plot(t, y3, label="phase C")
        ax.legend(loc="upper right")
    else:
        ax.plot(t, y)
    ax.set_xlabel("time (s)")
    ax.set_ylabel("amplitude")
    ax.set_title(f"{kind.replace('_', ' ')} — {freq:g} Hz, amplitude {amp:g}")
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)

    summary = {
        "kind": kind,
        "amplitude": amp,
        "frequency_hz": freq,
        "period_s": round(period, 6),
        "time_span_s": round(t_end, 6),
        "min": round(min(y), 6),
        "max": round(max(y), 6),
        "samples": len(t),
    }
    if kind == "damped_sine":
        summary["damping_per_s"] = float(damping)
        summary["final_magnitude"] = round(abs(y[-1]), 6)
    return {"path": str(out_path), "summary": summary}


def plot_bode(
    out_path: Path,
    *,
    kind: str = "rc_lowpass",
    r_ohm: float = 1000.0,
    l_H: float = 0.1,
    c_F: float = 1e-6,
    f_min: float = 1.0,
    f_max: float = 1e6,
    points: int = 300,
) -> dict:
    """Bode magnitude/phase plot. kind: rc_lowpass|rc_highpass|rlc_impedance."""
    plt = _plt()
    kind = kind.lower()
    f_min = float(f_min)
    f_max = float(f_max)
    if f_min <= 0 or f_max <= f_min:
        raise ValueError("require 0 < f_min < f_max")
    if int(points) < 10:
        raise ValueError("points must be >= 10")
    freqs = [f_min * (f_max / f_min) ** (i / (int(points) - 1)) for i in range(int(points))]

    mag_db: list[float] = []
    phase: list[float] = []
    for f in freqs:
        omega = 2 * math.pi * f
        if kind == "rc_lowpass":
            h = 1.0 / (1.0 + 1j * omega * float(r_ohm) * float(c_F))
        elif kind == "rc_highpass":
            h = (1j * omega * float(r_ohm) * float(c_F)) / (1.0 + 1j * omega * float(r_ohm) * float(c_F))
        elif kind == "rlc_impedance":
            z = complex(float(r_ohm), 0.0) + complex(0.0, omega * float(l_H))
            if float(c_F) > 0:
                z += complex(0.0, -1.0 / (omega * float(c_F)))
            h = z
        else:
            raise ValueError(f"unsupported bode kind: {kind!r}")
        mag_db.append(20 * math.log10(abs(h)))
        phase.append(math.degrees(cmath.phase(h)))

    out_path = _prepare(out_path)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 6), sharex=True)
    ax1.semilogx(freqs, mag_db)
    ax1.set_ylabel("magnitude (dB)")
    ax1.grid(True, which="both", alpha=0.3)
    ax1.set_title(f"Bode — {kind}")
    ax2.semilogx(freqs, phase)
    ax2.set_xlabel("frequency (Hz)")
    ax2.set_ylabel("phase (deg)")
    ax2.grid(True, which="both", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)

    corner = None
    if kind in ("rc_lowpass", "rc_highpass") and float(r_ohm) > 0 and float(c_F) > 0:
        corner = 1.0 / (2 * math.pi * float(r_ohm) * float(c_F))
    elif kind == "rlc_impedance" and float(l_H) > 0 and float(c_F) > 0:
        corner = 1.0 / (2 * math.pi * math.sqrt(float(l_H) * float(c_F)))
    return {
        "path": str(out_path),
        "summary": {
            "kind": kind,
            "f_min_hz": f_min,
            "f_max_hz": f_max,
            "points": len(freqs),
            "magnitude_db_at_fmin": round(mag_db[0], 3),
            "magnitude_db_at_fmax": round(mag_db[-1], 3),
            "phase_deg_at_fmin": round(phase[0], 3),
            "phase_deg_at_fmax": round(phase[-1], 3),
            "corner_frequency_hz": round(corner, 6) if corner else None,
            "R_ohm": float(r_ohm),
            "L_H": float(l_H),
            "C_F": float(c_F),
        },
    }


def plot_phasor(out_path: Path, phasors: list[dict]) -> dict:
    """Phasor diagram. phasors: [{"label": str, "magnitude": float, "angle_deg": float}]."""
    plt = _plt()
    if not phasors:
        raise ValueError("phasors must not be empty")
    out_path = _prepare(out_path)
    fig, ax = plt.subplots(figsize=(6, 6))
    resultant = 0j
    for item in phasors:
        mag = float(item.get("magnitude", 0.0))
        ang = math.radians(float(item.get("angle_deg", 0.0)))
        vec = complex(mag * math.cos(ang), mag * math.sin(ang))
        resultant += vec
        ax.annotate(
            "",
            xy=(vec.real, vec.imag),
            xytext=(0, 0),
            arrowprops={"arrowstyle": "->", "lw": 2, "color": "tab:blue"},
        )
        label = str(item.get("label", ""))
        ax.text(vec.real, vec.imag, f" {label} |{mag:g}∠{math.degrees(ang):g}°", fontsize=9)
    ax.annotate(
        "",
        xy=(resultant.real, resultant.imag),
        xytext=(0, 0),
        arrowprops={"arrowstyle": "->", "lw": 2.5, "color": "tab:red", "linestyle": "--"},
    )
    ax.text(
        resultant.real,
        resultant.imag,
        f" Σ |{abs(resultant):g}∠{math.degrees(cmath.phase(resultant)):g}°",
        color="tab:red",
        fontsize=9,
    )
    ax.axhline(0, color="k", lw=0.6)
    ax.axvline(0, color="k", lw=0.6)
    ax.grid(True, alpha=0.3)
    ax.set_aspect("equal", adjustable="datalim")
    ax.set_title("Phasor diagram")
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return {
        "path": str(out_path),
        "summary": {
            "phasors": len(phasors),
            "resultant_magnitude": round(abs(resultant), 6),
            "resultant_angle_deg": round(math.degrees(cmath.phase(resultant)), 6),
        },
    }
