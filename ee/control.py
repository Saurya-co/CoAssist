"""Linear control systems via python-control.

Transfer functions, state-space models, Bode/Nyquist/root-locus margins and
LQR. python-control (plus numpy/scipy) is an optional dependency — without it
the tool returns a usable ERROR instead of crashing the agent.

All results are numeric (computed, never estimated). Plots are optional and
written into the workspace like `plotter` output when matplotlib is available.
"""

from __future__ import annotations

from pathlib import Path

try:  # optional dependency
    import control
    import control.matlab as cm
except ImportError:  # pragma: no cover - tested with a stub
    control = None
    cm = None

try:  # matplotlib for optional plots
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except ImportError:  # pragma: no cover
    plt = None


def _tf(num: list[float], den: list[float]):
    if control is None:
        raise RuntimeError(
            "python-control is not installed — `pip install control` to use control_tool"
        )
    return control.tf(num, den)


def _ss(A, B, C, D):
    if control is None:
        raise RuntimeError(
            "python-control is not installed — `pip install control` to use control_tool"
        )
    return control.ss(A, B, C, D)


def _tf_info(tf) -> dict:
    poles = control.pole(tf)
    zeros = control.zero(tf)
    dc_gain = control.dcgain(tf)
    return {
        "poles": [complex(p).real for p in poles],
        "zeros": [complex(z).real for z in zeros],
        "dc_gain": float(dc_gain),
        "stable": all(complex(p).real < 0 for p in poles),
    }


def _plot_save(fig_name: str) -> str | None:
    if plt is None:
        return None
    plots_dir = Path.cwd() / "workspace" / "plots"
    plots_dir.mkdir(parents=True, exist_ok=True)
    out_path = plots_dir / f"{fig_name}.png"
    plt.savefig(str(out_path), dpi=150, bbox_inches="tight")
    plt.close()
    return str(out_path)


# ---------------------------------------------------------------- computations


def tf_info(num: list[float], den: list[float]) -> dict:
    tf = _tf(num, den)
    return {"transfer_function": {"num": num, "den": den}, **_tf_info(tf)}


def ss_info(A: list[list[float]], B: list[list[float]], C: list[list[float]], D: list[list[float]]) -> dict:
    sys = _ss(A, B, C, D)
    eigs = control.eig(sys)
    return {
        "state_space": {"A": A, "B": B, "C": C, "D": D},
        "eigenvalues": [complex(e).real for e in eigs],
        "stable": all(complex(e).real < 0 for e in eigs),
    }


def margins(num: list[float], den: list[float]) -> dict:
    tf = _tf(num, den)
    gm, pm, wcg, wcp = control.margin(tf)
    return {
        "gain_margin": float(gm) if gm is not None else None,
        "gain_margin_db": float(20 * __import__("math").log10(gm)) if gm else None,
        "phase_margin": float(pm) if pm is not None else None,
        "gain_crossover_freq": float(wcg) if wcg is not None else None,
        "phase_crossover_freq": float(wcp) if wcp is not None else None,
    }


def bode(num: list[float], den: list[float], plot: bool = False) -> dict:
    tf = _tf(num, den)
    mag, phase, omega = control.bode(tf, dB=True, deg=True, plot=False)
    result = {
        "frequencies": [float(w) for w in omega],
        "magnitude_db": [float(m) for m in mag],
        "phase_deg": [float(p) for p in phase],
    }
    if plot and plt is not None:
        plt.figure()
        control.bode_plot(tf, dB=True, deg=True)
        result["plot"] = _plot_save("control_bode")
    return result


def nyquist(num: list[float], den: list[float], plot: bool = False) -> dict:
    tf = _tf(num, den)
    real, imag, _ = control.nyquist_plot(tf, plot=False)
    encirclements = None  # qualitative; python-control doesn't expose N directly
    result = {
        "real": [float(r) for r in real],
        "imag": [float(i) for i in imag],
        "encirclements_of_minus1": encirclements,
    }
    if plot and plt is not None:
        plt.figure()
        control.nyquist_plot(tf)
        result["plot"] = _plot_save("control_nyquist")
    return result


def root_locus(num: list[float], den: list[float], plot: bool = False) -> dict:
    tf = _tf(num, den)
    poles_list = control.root_locus(tf, plot=False)
    final_poles = poles_list[-1] if poles_list else []
    result = {
        "trajectories": [[complex(p).real for p in branch] for branch in poles_list],
        "final_poles": [complex(p).real for p in final_poles],
    }
    if plot and plt is not None:
        plt.figure()
        control.root_locus_plot(tf)
        result["plot"] = _plot_save("control_root_locus")
    return result


def step_response(num: list[float], den: list[float], t: list[float] | None = None) -> dict:
    tf = _tf(num, den)
    if t is None:
        tout, yout = control.step_response(tf)
    else:
        tout, yout = control.step_response(tf, T=t)
    return {
        "time": [float(x) for x in tout],
        "response": [float(y) for y in yout],
        "steady_state": float(yout[-1]) if len(yout) else None,
        "overshoot": float(max(yout) - yout[-1]) if len(yout) else None,
    }


def lqr(A: list[list[float]], B: list[list[float]], Q: list[list[float]], R: list[list[float]]) -> dict:
    K, S, E = control.lqr(A, B, Q, R)
    return {
        "gain_K": [[float(v) for v in row] for row in K],
        "riccati_S": [[float(v) for v in row] for row in S],
        "closed_loop_eigenvalues": [complex(e).real for e in E],
    }
