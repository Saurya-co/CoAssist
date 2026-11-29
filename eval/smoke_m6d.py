"""M6d smoke tests — fully offline (no API key, no network).

    uv run python eval/smoke_m6d.py

Covers: schematic (schemdraw netlist render, stubbed), control_tool
(python-control tf/ss/margins/bode/nyquist/root_locus/step/lqr, stubbed),
signals_tool (scipy FFT/FIR/IIR/filter/nyquist_check — real), logic_tool
(sympy simplify/truth_table/sop/pos/kmap — real), powerflow_tool (pandapower,
stubbed), spice_tool (PySpice/ngspice availability-gated, stubbed), /quiz
export (genanki, stubbed), and registry wiring.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path
import types

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# ------------------------------------------------------------- stub heavy deps
class _SElement:
    def __init__(self, **k):
        self.k = k


class _SDrawing:
    def __init__(self, **k):
        self.added = []
        self.saved = None
    def add(self, el):
        self.added.append(el)
    def save(self, path, **k):
        self.saved = path
        Path(path).write_text("<svg/>", encoding="utf-8")


class _SElements:
    Resistor = _SElement
    Capacitor = _SElement
    Inductor = _SElement
    SourceV = _SElement
    SourceI = _SElement
    Battery = _SElement
    Line = _SElement
    Ground = _SElement
    Node = _SElement
    Dot = _SElement
    Open = _SElement
    Short = _SElement


sd = types.ModuleType("schemdraw")
sd.Drawing = _SDrawing
sd.elements = _SElements()
syse = types.ModuleType("schemdraw.elements")
for name in ("Resistor", "Capacitor", "Inductor", "SourceV", "SourceI", "Battery",
             "Line", "Ground", "Node", "Dot", "Open", "Short"):
    setattr(syse, name, _SElement)
sys.modules["schemdraw"] = sd
sys.modules["schemdraw.elements"] = syse

# --- control stub ---
class _LTI:
    def __init__(self, **k):
        self.k = k


class _Control:
    @staticmethod
    def tf(num, den):
        return _LTI(num=num, den=den)
    @staticmethod
    def ss(A, B, C, D):
        return _LTI(A=A, B=B, C=C, D=D)
    @staticmethod
    def pole(sys):
        return [-1.0, -2.0]
    @staticmethod
    def zero(sys):
        return [-0.5]
    @staticmethod
    def dcgain(sys):
        return 1.0
    @staticmethod
    def margin(sys):
        return (2.0, 45.0, 10.0, 20.0)  # gm, pm, wcg, wcp
    @staticmethod
    def bode(sys, dB=True, deg=True, plot=False):
        n = 4
        return ([0.0]*n, [0.0]*n, [1.0, 10.0, 100.0, 1000.0])
    @staticmethod
    def bode_plot(sys, dB=True, deg=True):
        pass
    @staticmethod
    def nyquist_plot(sys, plot=False):
        return ([1.0, 0.0, -1.0], [0.0, 1.0, 0.0], None)
    @staticmethod
    def root_locus(sys, plot=False):
        return [[-1.0, -0.5], [-2.0, -1.5]]
    @staticmethod
    def root_locus_plot(sys):
        pass
    @staticmethod
    def step_response(sys, T=None):
        return ([0.0, 1.0, 2.0], [0.0, 0.5, 1.0])
    @staticmethod
    def lqr(A, B, Q, R):
        return ([[1.0, 0.0]], [[2.0]], [-1.0])
    @staticmethod
    def eig(sys):
        return [-1.0, -2.0]


ctl = types.ModuleType("control")
ctl.tf = _Control.tf
ctl.ss = _Control.ss
ctl.pole = _Control.pole
ctl.zero = _Control.zero
ctl.dcgain = _Control.dcgain
ctl.margin = _Control.margin
ctl.bode = _Control.bode
ctl.bode_plot = _Control.bode_plot
ctl.nyquist_plot = _Control.nyquist_plot
ctl.root_locus = _Control.root_locus
ctl.root_locus_plot = _Control.root_locus_plot
ctl.step_response = _Control.step_response
ctl.lqr = _Control.lqr
ctl.eig = _Control.eig
sys.modules["control"] = ctl
sys.modules["control.matlab"] = ctl

# --- matplotlib stub (needed by control plots) ---
import matplotlib  # noqa: E402
matplotlib.use("Agg")


# --- pandapower stub ---
class _ResBus:
    def __init__(self):
        self.rows = [
            _BusRow(1.0, 0.0, 0.0, 0.0),
            _BusRow(1.0, 0.0, 0.0, 0.0),
        ]

    def iterrows(self):
        return list(enumerate(self.rows))


class _BusRow:
    def __init__(self, vm_pu, va_deg, p_mw, q_mvar):
        self.vm_pu = vm_pu
        self.va_deg = va_deg
        self.p_mw = p_mw
        self.q_mvar = q_mvar


class _ResLine:
    def __init__(self):
        self.rows = [_LineRow(50.0, 10.0, 5.0, 0.1)]

    def iterrows(self):
        return list(enumerate(self.rows))


class _LineRow:
    def __init__(self, loading_percent, p_from_mw, q_from_mvar, i_from_ka):
        self.loading_percent = loading_percent
        self.p_from_mw = p_from_mw
        self.q_from_mvar = q_from_mvar
        self.i_from_ka = i_from_ka


class _PNet:
    def __init__(self):
        self.converged = True
        self.res_bus = _ResBus()
        self.res_line = _ResLine()


pp = types.ModuleType("pandapower")
_state = {"n": 0, "converged": True}


def _create_bus(pnet, vn_kv, name):
    _state["n"] += 1
    return _state["n"] - 1


def _create_line(pnet, from_bus, to_bus, length_km, std_type, name):
    return _state["n"]


def _create_load(pnet, bus, p_mw, q_mvar, name):
    return _state["n"]


def _create_gen(pnet, bus, p_mw, vm_pu, name):
    return _state["n"]


def _create_shunt(pnet, bus, p_mw, q_mvar, name):
    return _state["n"]


def runpp(pnet):
    pass


def _mk_net():
    return _PNet()


pp.create_empty_network = _mk_net
pp.create_bus = _create_bus
pp.create_line = _create_line
pp.create_load = _create_load
pp.create_gen = _create_gen
pp.create_shunt = _create_shunt
pp.runpp = runpp
sys.modules["pandapower"] = pp

# --- PySpice + ngspice shim ---
class _FakeCircuit:
    nodes = ["n1", "gnd"]
    def __init__(self, text):
        self.text = text
    def simulator(self, temperature=25, nominal_temperature=25):
        return _FakeSim()


class _FakeAnalysis:
    frequency = [1.0, 10.0, 100.0]
    def __getitem__(self, node):
        class _V:
            def __getitem__(self, i):
                return complex(1.0, 0.0)
        return _V()


class _FakeSim:
    def ac(self, start_frequency, stop_frequency, number_of_points, variation):
        return _FakeAnalysis()


pyspice = types.ModuleType("PySpice")
pn = types.ModuleType("PySpice.Spice.Netlist")
pn.Circuit = _FakeCircuit
pyspice.Spice = types.ModuleType("PySpice.Spice")
pyspice.Spice.Netlist = pn
sys.modules["PySpice"] = pyspice
sys.modules["PySpice.Spice"] = pyspice.Spice
sys.modules["PySpice.Spice.Netlist"] = pn

unit = types.ModuleType("PySpice.Unit")
for u in ("u_Hz", "u_kHz", "u_MHz", "u_V", "u_Ohm", "u_F", "u_H"):
    setattr(unit, u, object())
sys.modules["PySpice.Unit"] = unit

# ngspice shim binary
_ngspice_shim = Path(tempfile.mkdtemp()) / "ngspice"
_ngspice_shim.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
_ngspice_shim.chmod(_ngspice_shim.stat().st_mode | stat.S_IXUSR)
os.environ["PATH"] = str(_ngspice_shim.parent) + os.pathsep + os.environ.get("PATH", "")

# --- genanki stub ---
class _GModel:
    def __init__(self, mid, name, fields, templates):
        self.mid = mid
class _GNote:
    def __init__(self, model, fields):
        self.fields = fields
class _GDeck:
    def __init__(self, did, name):
        self.did = did
        self.notes = []
    def add_note(self, note):
        self.notes.append(note)
class _GPackage:
    def __init__(self, deck):
        self.deck = deck
    def write_to_file(self, path):
        Path(path).write_bytes(b"APKG")


gk = types.ModuleType("genanki")
gk.Model = _GModel
gk.Note = _GNote
gk.Deck = _GDeck
gk.Package = _GPackage
sys.modules["genanki"] = gk

# ---------------------------------------------------------------- imports

from app.session import Session  # noqa: E402
from core.tools import build_default_registry  # noqa: E402
from study.profile import StudentProfile  # noqa: E402
from study.quiz import export_apkg  # noqa: E402

PASS = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS
    if not ok:
        print(f"FAIL  {name}  {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"ok    {name}" + (f"  ({detail})" if detail else ""))


# ---------------------------------------------------------------- registry

def test_registry(tmp: Path) -> None:
    s = Session()
    names = s.registry.names()
    for t in ("schematic", "control_tool", "signals_tool", "logic_tool",
              "powerflow_tool", "spice_tool"):
        check(f"{t} registered", t in names, str(names))
    s.close()


# ---------------------------------------------------------------- schematic

def test_schematic_render(tmp: Path) -> None:
    s = Session()
    r = s.registry
    out = r.execute("schematic", {
        "action": "render",
        "output": "svg",
        "netlist": [
            {"el": "source_v", "kwargs": {"v": 12}},
            {"el": "resistor", "kwargs": {"r": 1000}},
            {"el": "capacitor", "kwargs": {"c": 100e-6}},
            {"el": "ground", "kwargs": {}},
        ],
    })
    check("schematic rendered", "rendered 4 element(s)" in out and ".svg" in out, out)
    plots_dir = s.config.workspace / "plots"
    check("svg file written", any(p.suffix == ".svg" for p in plots_dir.iterdir()), str(list(plots_dir.iterdir())))
    s.close()


# ---------------------------------------------------------------- control

def test_control_actions(tmp: Path) -> None:
    s = Session()
    r = s.registry
    out = r.execute("control_tool", {"action": "tf", "num": [1], "den": [1, 2, 1]})
    check("control tf", "poles" in out and "stable" in out, out)
    out = r.execute("control_tool", {"action": "margins", "num": [1], "den": [1, 2, 1]})
    check("control margins", "gain_margin" in out and "phase_margin" in out, out)
    out = r.execute("control_tool", {"action": "bode", "num": [1], "den": [1, 2, 1], "plot": True})
    check("control bode", "magnitude_db" in out, out)
    out = r.execute("control_tool", {"action": "nyquist", "num": [1], "den": [1, 2, 1]})
    check("control nyquist", "real" in out, out)
    out = r.execute("control_tool", {"action": "root_locus", "num": [1], "den": [1, 2, 1]})
    check("control root_locus", "trajectories" in out, out)
    out = r.execute("control_tool", {"action": "step", "num": [1], "den": [1, 2, 1]})
    check("control step", "response" in out, out)
    out = r.execute("control_tool", {"action": "lqr", "A": [[0, 1], [0, 0]], "B": [[0], [1]], "Q": [[1, 0], [0, 1]], "R": [[1]]})
    check("control lqr", "gain_K" in out, out)
    s.close()


# ---------------------------------------------------------------- signals

def test_signals(tmp: Path) -> None:
    s = Session()
    r = s.registry
    out = r.execute("signals_tool", {"action": "fft", "samples": [1, 0, -1, 0, 1, 0, -1, 0], "fs": 8})
    check("signals fft", "frequencies" in out and "magnitude" in out, out)
    out = r.execute("signals_tool", {"action": "design_fir", "numtaps": 5, "cutoff": 1000, "fs": 8000})
    check("signals design_fir", "coefficients" in out, out)
    out = r.execute("signals_tool", {"action": "design_iir", "ftype": "butter", "order": 2, "wn": 1000, "fs": 8000})
    check("signals design_iir", "b" in out and "a" in out, out)
    out = r.execute("signals_tool", {"action": "apply_filter", "samples": [0.1, 0.2, 0.3], "b": [0.5, 0.5]})
    check("signals apply_filter", "output" in out, out)
    out = r.execute("signals_tool", {"action": "nyquist_check", "signal_max_freq": 3, "fs": 8})
    check("signals nyquist ok", "satisfied" in out, out)
    out = r.execute("signals_tool", {"action": "nyquist_check", "signal_max_freq": 10, "fs": 8})
    check("signals nyquist fail", "satisfied" in out and "False" in out, out)
    s.close()


# ---------------------------------------------------------------- logic

def test_logic(tmp: Path) -> None:
    s = Session()
    r = s.registry
    out = r.execute("logic_tool", {"action": "simplify", "expression": "(A and B) or (A and ~B)", "form": "dnf"})
    check("logic simplify", "simplified" in out, out)
    out = r.execute("logic_tool", {"action": "truth_table", "expression": "A and B"})
    check("logic truth_table", "rows" in out and "out" in out, out)
    out = r.execute("logic_tool", {"action": "sop", "variables": ["A", "B"], "minterms": [1, 2]})
    check("logic sop", "sop" in out, out)
    out = r.execute("logic_tool", {"action": "pos", "variables": ["A", "B"], "maxterms": [0, 3]})
    check("logic pos", "pos" in out, out)
    out = r.execute("logic_tool", {"action": "kmap", "variables": ["A", "B", "C"], "minterms": [1, 2, 4, 7]})
    check("logic kmap", "sop" in out, out)
    s.close()


# ---------------------------------------------------------------- powerflow

def test_powerflow(tmp: Path) -> None:
    s = Session()
    r = s.registry
    out = r.execute("powerflow_tool", {
        "action": "run",
        "net": {
            "buses": [{"name": "b1", "vn_kv": 110}, {"name": "b2", "vn_kv": 110}],
            "lines": [{"name": "l1", "from_bus": 0, "to_bus": 1, "length_km": 10, "std_type": "x"}],
            "loads": [{"bus": 1, "p_mw": 10, "q_mvar": 5}],
            "gens": [{"bus": 0, "p_mw": 20, "vm_pu": 1.0}],
        },
    })
    check("powerflow run", "converged" in out and "buses" in out, out)
    s.close()


# ---------------------------------------------------------------- spice

def test_spice_unavailable_without_binary() -> None:
    # remove ngspice shim from PATH to simulate absence
    orig_path = os.environ["PATH"]
    os.environ["PATH"] = os.pathsep.join(
        p for p in orig_path.split(os.pathsep) if str(_ngspice_shim.parent) not in p
    )
    import ee.spice as spmod

    orig_available = spmod._ngspice_available
    spmod._ngspice_available = lambda: False
    try:
        from app.session import Session
        s = Session()
        r = s.registry
        out = r.execute("spice_tool", {"action": "ac_sweep", "netlist": "circuit"})
        check("spice unavailable → ERROR", out.startswith("ERROR"), out)
        s.close()
    finally:
        spmod._ngspice_available = orig_available
        os.environ["PATH"] = orig_path


def test_spice_available(tmp: Path) -> None:
    # ngspice shim is on PATH; PySpice stubbed → should produce a result dict
    import ee.spice as spmod

    spmod._ngspice_available = lambda: shutil.which("ngspice") is not None
    s = Session()
    r = s.registry
    out = r.execute("spice_tool", {"action": "ac_sweep", "netlist": "circuit", "start_freq": 1, "stop_freq": 1e6, "points": 3})
    check("spice sweep result", "frequencies" in out and "magnitude" in out, out)
    s.close()


# ---------------------------------------------------------------- quiz export

def test_quiz_export(tmp: Path) -> None:
    profile = StudentProfile(tmp / "study.db")
    profile.add_quiz_item(
        topic="circuits",
        question="What is Ohm's law?",
        choices=["V=IR", "V=I/R", "I=VR", "R=VI"],
        answer_index=0,
        answer="V=IR",
        explanation="Ohm's law",
        citation="[Book p.1]",
    )
    out = tmp / "quiz.apkg"
    result = export_apkg(profile, str(out), deck_name="Circuits")
    check("quiz export", "file" in result and result["notes"] == 1, str(result))
    check("apkg written", out.exists() and out.read_bytes() == b"APKG", str(out))


# ---------------------------------------------------------------- main

def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentic_m6d_"))
    try:
        test_registry(tmp)
        test_schematic_render(tmp)
        test_control_actions(tmp)
        test_signals(tmp)
        test_logic(tmp)
        test_powerflow(tmp)
        test_spice_unavailable_without_binary()
        test_spice_available(tmp)
        test_quiz_export(tmp)
        print(f"\nALL {PASS} CHECKS PASSED")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
