"""SPICE circuit simulation via PySpice / ngspice (optional, availability-gated).

Per DECISIONS #011: native SPICE binaries are not part of the core toolchain.
This tool only works when PySpice and an ngspice shared library/binary are
present; otherwise it returns a usable ERROR and never blocks the agent.
"""

from __future__ import annotations

import shutil


def _ngspice_available() -> bool:
    return shutil.which("ngspice") is not None


def ac_sweep(
    netlist: str,
    *,
    start_freq: float = 1.0,
    stop_freq: float = 1e6,
    points: int = 50,
    variation: str = "dec",
) -> dict:
    """Run an AC sweep on a PySpice netlist.

    netlist: PySpice circuit netlist text.
    Returns frequency, magnitude (V/V) and phase (deg) of the output node,
    or an ERROR string when PySpice/ngspice is unavailable.
    """
    try:
        from PySpice.Spice.Netlist import Circuit  # noqa: F401
        from PySpice.Unit import u_Hz, u_kHz, u_MHz  # noqa: F401
    except ImportError as exc:
        return {
            "error": (
                "PySpice is not installed — `pip install PySpice` and an ngspice "
                "shared library are required for spice_tool"
            ),
            "detail": str(exc),
        }
    if not _ngspice_available():
        return {
            "error": (
                "ngspice binary not found on PATH — install ngspice to use spice_tool"
            ),
        }

    try:
        from PySpice.Spice.Netlist import Circuit
    except ImportError as exc:  # pragma: no cover
        return {"error": "PySpice import failed", "detail": str(exc)}

    try:
        circuit = Circuit(netlist)
    except Exception as exc:  # pragma: no cover - netlist parse errors
        return {"error": "invalid PySpice netlist", "detail": str(exc)}

    simulator = circuit.simulator(temperature=25, nominal_temperature=25)
    unit = {"dec": 1, "oct": 2, "lin": 3}.get(variation, 1)
    try:
        analysis = simulator.ac(
            start_frequency=start_freq,
            stop_frequency=stop_freq,
            number_of_points=int(points),
            variation=variation,
        )
    except Exception as exc:  # pragma: no cover - runtime sim errors
        return {"error": "ac sweep failed", "detail": str(exc)}

    # PySpice analysis object: frequencies and complex node voltages.
    try:
        freqs = [float(f) for f in analysis.frequency]
    except Exception:
        freqs = []
    mags = []
    phases = []
    # Pick the last non-ground node as output (best effort).
    try:
        node_names = [str(n) for n in circuit.nodes]
        out_node = node_names[-1] if node_names else None
    except Exception:
        out_node = None
    if out_node is not None:
        for i, freq in enumerate(analysis.frequency):
            v = complex(analysis[out_node][i])
            mags.append(abs(v))
            phases.append(float(__import__("cmath").phase(v) * 180 / __import__("math").pi))
    else:
        mags = [0.0] * len(freqs)
        phases = [0.0] * len(freqs)

    return {
        "frequencies": freqs,
        "magnitude": mags,
        "phase_deg": phases,
        "output_node": str(out_node) if out_node else None,
        "points": len(freqs),
    }
