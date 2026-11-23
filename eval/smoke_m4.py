"""M4 smoke tests — fully offline (no API key, no network).

    uv run python eval/smoke_m4.py

Covers: phasor math (impedance, complex power, pf correction, resonance, dB,
three-phase), DC circuits (dividers, Thevenin/Norton, nodal solve, Thevenin
equivalent, superposition), numerical simulation vs closed form, matplotlib
plots, SM-2 scheduling, topic mastery, quiz JSON parsing + grounding +
grading, syllabus parsing + schedule building/adaptation, and tool wiring.
"""

from __future__ import annotations

import math
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import StudyCfg
from core.tools import build_default_registry
from ee import CIRCUIT_SPEC, PHASOR_SPEC, PLOTTER_SPEC, SIM_SPEC
from ee import circuits, phasor
from ee.plotter import plot_bode, plot_phasor, plot_waveform
from ee.sim import rc_steady_state, simulate_rc, simulate_rl, simulate_series_rlc
from study.planner import adapt_schedule, build_schedule, parse_syllabus
from study.profile import StudentProfile, sm2_update
from study.prompts import system_prompt_for
from study.quiz import QuizManager, ground_item, parse_quiz_json

PASS = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS
    if not ok:
        print(f"FAIL  {name}  {detail}")
        raise SystemExit(1)
    PASS += 1
    print(f"ok    {name}" + (f"  ({detail})" if detail else ""))


def close(a: float, b: float, tol: float = 1e-3) -> bool:
    return abs(a - b) <= tol * max(1.0, abs(b))


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="agentic_m4_"))

    try:
        # ------------------------------------------------ phasor math
        p = phasor.rect_to_polar(3, 4)
        check("rect->polar magnitude", close(p["magnitude"], 5.0))
        check("rect->polar angle", close(p["angle_deg"], 53.130102, 1e-5))

        q = phasor.polar_to_rect(5, 53.130102)
        check("polar->rect real", close(q["real"], 3.0, 1e-4))
        check("polar->rect imag", close(q["imag"], 4.0, 1e-4))

        imp = phasor.impedance(50, R=100, L=0.1, C=1e-6)
        z = imp["total_impedance_ohm"]
        check("series impedance real", close(z["real"], 100.0))
        check(
            "series impedance imag",
            close(z["imag"], 2 * math.pi * 50 * 0.1 - 1 / (2 * math.pi * 50 * 1e-6)),
        )
        check(
            "series impedance magnitude",
            close(imp["total_impedance_polar"]["magnitude"], abs(complex(z["real"], z["imag"]))),
        )

        par = phasor.impedance(1000, R=1000, C=1e-6, topology="parallel")
        pz = par["total_impedance_ohm"]
        g = 1 / 1000
        b = 2 * math.pi * 1000 * 1e-6
        check(
            "parallel impedance (analytic)",
            close(pz["real"], g / (g * g + b * b)),
            f"{pz['real']} vs {g / (g * g + b * b)}",
        )
        check("parallel impedance imag negative", close(pz["imag"], -b / (g * g + b * b)))

        power = phasor.complex_power(
            {"magnitude": 100, "angle_deg": 0}, {"magnitude": 10, "angle_deg": -30}
        )
        check("complex power P", close(power["real_power_W"], 1000 * math.cos(math.radians(30))))
        check("complex power Q inductive", close(power["reactive_power_var"], 500.0))
        check("complex power S", close(power["apparent_power_VA"], 1000.0))
        check("power factor", close(power["power_factor"], math.cos(math.radians(30))))
        check("power nature", power["nature"].startswith("inductive"))

        pfc = phasor.power_factor_correction(1000, 0.8, 0.95, voltage_V=230, frequency_hz=50)
        expected_q = 1000 * (math.tan(math.acos(0.8)) - math.tan(math.acos(0.95)))
        check("pf correction reactive power", close(pfc["required_reactive_power_var"], expected_q))
        check(
            "pf correction capacitance",
            close(pfc["capacitance_F"], expected_q / (2 * math.pi * 50 * 230**2)),
        )

        res = phasor.resonance(R=10, L=0.1, C=1e-6)
        check("resonance f0", close(res["resonant_frequency_hz"], 1 / (2 * math.pi * math.sqrt(0.1 * 1e-6))))
        check("resonance Q", close(res["quality_factor"], (1 / 10) * math.sqrt(0.1 / 1e-6)))
        check("resonance bandwidth", close(res["bandwidth_hz"], 10 / (2 * math.pi * 0.1)))

        check("decibel power", close(phasor.decibel(100, 1, "power")["decibels"], 20.0))
        check("decibel amplitude", close(phasor.decibel(10, 1, "amplitude")["decibels"], 20.0))

        three = phasor.three_phase(400, 10, 0.8, "star")
        check("three-phase V_phase", close(three["voltage_phase_V"], 400 / math.sqrt(3)))
        check("three-phase S", close(three["apparent_power_VA"], math.sqrt(3) * 400 * 10))
        check("three-phase P", close(three["real_power_W"], math.sqrt(3) * 400 * 10 * 0.8))
        delta = phasor.three_phase(400, 10, 1.0, "delta")
        check("delta I_phase", close(delta["current_phase_A"], 10 / math.sqrt(3)))

        # ------------------------------------------------ DC circuits
        vd = circuits.voltage_divider(10, [100, 200])
        check("divider current", close(vd["current_A"], 10 / 300))
        check("divider drops", close(vd["drops"][1]["voltage_V"], 10 * 200 / 300))

        cd = circuits.current_divider(1, [100, 200])
        check("current divider voltage", close(cd["voltage_V"], 1 * (1 / (1 / 100 + 1 / 200))))
        check("current divider branches", close(cd["branches"][0]["current_A"], 2 / 3))

        tl = circuits.thevenin_load(10, 100, 50)
        check("thevenin load current", close(tl["load_current_A"], 10 / 150))
        check("thevenin load power", close(tl["load_power_W"], (10 / 150) ** 2 * 50))
        check("max power transfer", close(tl["max_power_W"], 10**2 / (4 * 100)))

        check("thevenin->norton", close(circuits.thevenin_to_norton(10, 100)["i_n_A"], 0.1))
        check("norton->thevenin", close(circuits.norton_to_thevenin(0.1, 100)["v_th_V"], 10.0))

        rc = circuits.rc_step_response(1000, 1e-6, 5, 1e-3)
        check("rc tau", close(rc["time_constant_s"], 1e-3))
        check("rc voltage at tau", close(rc["capacitor_voltage_V"], 5 * (1 - math.exp(-1))))
        check("rc current at tau", close(rc["source_current_A"], 5 / 1000 * math.exp(-1)))

        rct = circuits.rc_charge_time(1000, 1e-6, 0.632)
        check("rc 63.2% time ~ tau", close(rct["time_s"], 1e-3, 1e-2))

        net = [
            {"type": "voltage_source", "from": "src", "to": "0", "value": 10, "id": "V1"},
            {"type": "resistor", "from": "src", "to": "a", "value": 100, "id": "R1"},
            {"type": "resistor", "from": "a", "to": "0", "value": 200, "id": "R2"},
        ]
        nodal = circuits.nodal_solve(net)
        check("nodal node voltage", close(nodal["node_voltages_V"]["a"], 10 * 200 / 300))
        check("nodal resistor current", close(nodal["resistor_currents"][0]["current_A"], 10 / 300))
        check("nodal reports convention", "convention" in nodal and "V(from)" in nodal["convention"])
        check(
            "nodal source current polarity",
            nodal["source_currents_A"]["V1"]["from"] == "src"
            and nodal["source_currents_A"]["V1"]["to"] == "0"
            and close(nodal["source_currents_A"]["V1"]["current_out_of_from_A"], 10 / 300),
        )
        # A source from '0' to 'a' keeps V(0) - V(a) = value (SPICE-like polarity).
        rev = circuits.nodal_solve(
            [
                {"type": "voltage_source", "from": "0", "to": "a", "value": 10, "id": "V1"},
                {"type": "resistor", "from": "a", "to": "0", "value": 100, "id": "R1"},
            ]
        )
        check("nodal reversed source polarity", close(rev["node_voltages_V"]["a"], -10.0))
        check(
            "nodal reversed source current",
            close(rev["source_currents_A"]["V1"]["current_out_of_from_A"], 0.1),
        )

        thev = circuits.thevenin_equivalent(net, "a", "0")
        check("thevenin equivalent Vth", close(thev["v_th_V"], 10 * 200 / 300))
        check("thevenin equivalent Rth", close(thev["r_th_ohm"], 100 * 200 / 300))
        check(
            "thevenin equivalent cross-check",
            close(thev["r_th_test_source_ohm"], 100 * 200 / 300),
        )

        sup = circuits.superposition(
            [
                {"type": "voltage_source", "from": "s1", "to": "0", "value": 10, "id": "V1"},
                {"type": "voltage_source", "from": "s2", "to": "0", "value": 6, "id": "V2"},
                {"type": "resistor", "from": "s1", "to": "m", "value": 100, "id": "R1"},
                {"type": "resistor", "from": "s2", "to": "m", "value": 50, "id": "R2"},
                {"type": "resistor", "from": "m", "to": "0", "value": 100, "id": "R3"},
            ],
            "R3",
        )
        check("superposition total", close(sup["total_current_A"], 0.055))
        check("superposition contributions", len(sup["contributions"]) == 2)
        check("superposition reports direction", sup["target_terminals"] == {"from": "m", "to": "0"})

        # ------------------------------------------------ simulation
        sim_rc = simulate_rc(1000, 1e-6, 5, t_end_s=0.005, steps=300)
        check("sim rc matches analytic", sim_rc["max_error_vs_analytic_V"] < 1e-6, str(sim_rc["max_error_vs_analytic_V"]))
        sim_rl = simulate_rl(100, 0.1, 5, t_end_s=0.01, steps=300)
        check("sim rl matches analytic", sim_rl["max_error_vs_analytic_A"] < 1e-6, str(sim_rl["max_error_vs_analytic_A"]))
        sim_rlc = simulate_series_rlc(10, 0.1, 1e-6, 5, t_end_s=0.1, steps=8000)
        check("sim rlc underdamped", sim_rlc["underdamped"] is True)
        check("sim rlc peak current positive", sim_rlc["peak_current_A"] > 0)
        check(
            "sim rlc settles near source",
            abs(sim_rlc["final_capacitor_voltage_V"] - 5) < 0.5,
            str(sim_rlc["final_capacitor_voltage_V"]),
        )
        steady = rc_steady_state(1000, 1e-6, 1.0, 159.1549)
        check("rc corner frequency", close(steady["corner_frequency_hz"], 159.1549, 1e-3))
        check("rc corner gain -3dB", close(steady["gain_db"], -3.0103, 1e-3))

        # ------------------------------------------------ plotting
        wave = plot_waveform("sine", tmp / "plots" / "wave.png", amplitude=2.0, frequency=50.0)
        check("waveform png written", Path(wave["path"]).exists() and Path(wave["path"]).stat().st_size > 1000)
        check("waveform summary", wave["summary"]["max"] == 2.0 and wave["summary"]["period_s"] == 0.02)

        bode = plot_bode(tmp / "plots" / "bode.png", kind="rc_lowpass", r_ohm=1000, c_F=1e-6)
        check("bode png written", Path(bode["path"]).exists() and Path(bode["path"]).stat().st_size > 1000)
        check("bode corner", close(bode["summary"]["corner_frequency_hz"], 159.1549, 1e-3))

        ph = plot_phasor(
            tmp / "plots" / "phasor.png",
            [{"label": "V", "magnitude": 100, "angle_deg": 0}, {"label": "I", "magnitude": 10, "angle_deg": -30}],
        )
        check("phasor png written", Path(ph["path"]).exists() and Path(ph["path"]).stat().st_size > 1000)
        check(
            "phasor resultant",
            close(ph["summary"]["resultant_magnitude"], abs(complex(100, 0) + 10 * complex(math.cos(math.radians(-30)), math.sin(math.radians(-30))))),
        )

        # ------------------------------------------------ tool wiring
        registry = build_default_registry(
            tmp / "ws",
            extra_tools=[PHASOR_SPEC, CIRCUIT_SPEC, SIM_SPEC, PLOTTER_SPEC],
        )
        for name in ("phasor_tool", "circuit_tool", "circuit_sim", "plotter"):
            check(f"tool registered: {name}", name in registry.names())

        out = registry.execute("phasor_tool", {"action": "impedance", "frequency_hz": 50, "R": 100, "L": 0.1})
        check("phasor tool output", "total_impedance_ohm" in out, out[:80])

        out = registry.execute(
            "circuit_tool", {"action": "nodal", "elements": net, "reference": "0"}
        )
        check("circuit tool nodal output", "node_voltages_V" in out)

        out = registry.execute(
            "circuit_sim", {"action": "rc_step", "r_ohm": 1000, "c_F": 1e-6, "v_source": 5, "steps": 50}
        )
        check("sim tool cross-check field", "max_error_vs_analytic_V" in out)

        out = registry.execute(
            "plotter",
            {"action": "waveform", "kind": "sine", "frequency": 60, "cycles": 2},
        )
        check("plotter tool writes into workspace", "path" in out and "plots" in out)
        plotted = Path(out.split("path:")[1].splitlines()[0].strip())
        check("plotter tool file exists", plotted.exists() and plotted.stat().st_size > 1000)

        out = registry.execute("phasor_tool", {"action": "bogus"})
        check("unknown action reports error", "unknown action" in out.lower(), out[:80])

        # ------------------------------------------------ SM-2 + profile
        ease, interval, reps = sm2_update(2.5, 0, 0, 5)
        check("sm2 first success", interval == 1.0 and reps == 1)
        ease1, interval, reps = sm2_update(ease, interval, reps, 5)
        check("sm2 second success", interval == 6.0 and reps == 2)
        ease2, interval, reps = sm2_update(ease1, interval, reps, 5)
        check("sm2 third success multiplies ease", close(interval, 6 * ease1), f"{interval} vs {6 * ease1}")
        ease2, interval2, reps2 = sm2_update(ease2, interval, reps, 1)
        check("sm2 failure resets", reps2 == 0 and interval2 == 1.0)
        check("sm2 ease floor", sm2_update(1.3, 1, 0, 0)[0] >= 1.3)

        profile = StudentProfile(tmp / "study.db")
        m1 = profile.record_attempt("Kirchhoff laws", True)
        m2 = profile.record_attempt("Kirchhoff laws", True)
        check("mastery increases", close(m1, 0.3) and close(m2, 0.51), f"{m1} {m2}")
        profile.record_attempt("Capacitors", False)
        check("weak topic detected", [t["topic"] for t in profile.weak_topics()] == ["Capacitors"])
        check("topic stats", profile.topics()[0]["attempts"] >= 1)

        item_id = profile.add_quiz_item(
            topic="Kirchhoff laws",
            question="KVL states that?",
            choices=["sum of voltages is zero", "sum of currents is zero", "power is zero", "charge is zero"],
            answer_index=0,
            answer="sum of voltages around a loop is zero",
            explanation="KVL follows from conservation of energy",
            citation="[Fundamentals p.3]",
        )
        due = profile.due_items(limit=5)
        check("new item is due", len(due) == 1 and due[0].id == item_id)
        updated = profile.record_quiz_attempt(item_id, True, 5)
        check("attempt schedules next review", updated.interval_days == 1.0 and updated.repetitions == 1)
        check("attempt leaves due queue", len(profile.due_items(limit=5)) == 0)
        check("attempt updates mastery", close(profile.mastery("Kirchhoff laws"), 0.657))
        check("quiz stats", profile.quiz_stats()["attempts"] == 1 and profile.quiz_stats()["correct"] == 1)

        # ------------------------------------------------ quiz parsing/grading
        raw = """Here you go:
```json
[
  {"question": "What is KVL?", "choices": ["a", "b", "c", "d"], "answer_index": 1,
   "answer": "b", "explanation": "sum of voltages", "topic": "KVL", "citation": "[Book p.3]"}
]
```"""
        items = parse_quiz_json(raw)
        check("quiz json parsed from fence", len(items) == 1 and items[0]["answer_index"] == 1)
        check("quiz json trailing comma tolerated", len(parse_quiz_json('[{"question":"q","choices":["a","b"],"answer_index":0,},]')) == 1)
        check("quiz json invalid -> empty", parse_quiz_json("no json here") == [])
        check("quiz json answer text fallback", len(parse_quiz_json('[{"question":"q","choices":["x","y"],"answer":"y"}]')) == 1)

        ok, why = ground_item(
            {"answer": "sum of voltages around a loop is zero", "explanation": "conservation of energy"},
            ["Kirchhoff's voltage law states that the algebraic sum of voltages around a closed loop is zero."],
        )
        check("grounded item accepted", ok, why)
        ok, _ = ground_item(
            {"answer": "the boiling point of water is 100 degrees Celsius", "explanation": "physics"},
            ["Kirchhoff's voltage law states that the sum of voltages around a loop is zero."],
        )
        check("ungrounded item rejected", not ok)

        manager = QuizManager(profile, None)
        item = profile.get_item(item_id)
        correct, reason = manager.grade(item, "A")
        check("grade by letter", correct and "option A" in reason)
        correct, _ = manager.grade(item, "2")
        check("grade by number wrong", not correct)
        correct, _ = manager.grade(item, "sum of voltages around a loop is zero")
        check("grade by content", correct)
        check("quality mapping", manager.quality_for(True, "x") == 5 and manager.quality_for(False) == 2)

        # ------------------------------------------------ planner
        syllabus = """EE201 — Circuit Analysis
Week 1: Circuit variables and Ohm's law
Week 2: Kirchhoff's laws and nodal analysis
Week 3: Thevenin and Norton theorems
Week 4: Sinusoidal steady state and phasors
"""
        topics = parse_syllabus(syllabus)
        check("syllabus topics parsed", len(topics) == 4, str(len(topics)))
        check("syllabus weeks parsed", topics[0]["week"] == 1 and topics[3]["week"] == 4)
        check("syllabus topic names", "Kirchhoff" in topics[1]["topic"], topics[1]["topic"])

        schedule = build_schedule(topics, weak_topics=["Kirchhoff's laws and nodal analysis"])
        check("schedule has learning + reviews", len(schedule) > len(topics))
        check("schedule sorted by week", all(
            (schedule[i].week, schedule[i].day_offset) <= (schedule[i + 1].week, schedule[i + 1].day_offset)
            for i in range(len(schedule) - 1)
        ))
        weak_entries = [e for e in schedule if "Kirchhoff" in e.topic]
        check("weak topic gets remediation", any("remediate" in e.focus for e in weak_entries))
        check("schedule dates assigned", all(e.due_date for e in schedule))

        adapted = adapt_schedule([e.as_dict() for e in schedule], ["Kirchhoff's laws and nodal analysis"])
        check("adapted plan keeps topics", {e.topic for e in adapted} == {t["topic"] for t in topics})
        check("adapted plan boosts weak topic", any("remediate" in e.focus for e in adapted if "Kirchhoff" in e.topic))

        profile.save_plan([e.as_dict() for e in schedule])
        check("plan persisted", len(profile.load_plan()) == len(schedule))

        # ------------------------------------------------ modes
        check("quiz mode prompt", "QUIZ" in (system_prompt_for("quiz") or ""))
        check("plan mode prompt", "PLAN" in (system_prompt_for("plan") or ""))
        check("general mode has no prompt override", system_prompt_for("general") is None)

        profile.close()
        print(f"\nALL {PASS} CHECKS PASSED")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
