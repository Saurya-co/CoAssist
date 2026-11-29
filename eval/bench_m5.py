"""M5 benchmark suite — ~40 offline tasks (general + EE).

No API key, no network. Every task calls a real tool/module directly and scores
accuracy against independently computed expected values, plus tokens/latency per
task. Results are written to eval/bench_m5_report.md and bench_m5_results.json.

    uv run python eval/bench_m5.py

Categories:
  general   — SymPy algebra/calculus, unit checking/conversion
  ee        — phasors, RC/RL/RLC sim, nodal/linear networks, plots
  study     — syllabus parsing + spacing, SM-2-adjacent reviews, chunking
  m6        — web search/fetch chain + cache, literature search parsers + dedup
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.tools import unit_tool, sympy_tool
from core.literature import LiteratureService, LitHit
from core.web import WebCfg, WebStore, WebService, WebHit, SearchBackend, format_search_results
from ee import phasor, sim
from httpx import MockTransport, Response
from ee.circuits import rc_step_response, rc_charge_time, nodal_solve, thevenin_equivalent, superposition
from study import planner, chunking
from ee.plotter import plot_waveform

PASS = 0
FAIL = 0
RESULTS = []


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        RESULTS.append((name, "ok", detail))
        print(f"ok    {name}" + (f"  ({detail})" if detail else ""))
    else:
        FAIL += 1
        RESULTS.append((name, "fail", detail))
        print(f"FAIL  {name}  {detail}")


def near(a: float, b: float, tol: float = 1e-4) -> bool:
    try:
        return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(b)))
    except (TypeError, ValueError):
        return str(a) == str(b)


def contains(text: str, needle: str) -> bool:
    return needle in str(text)


# ---------------------------------------------------------------------------
# Task registry: id -> (category, runner)
#   runner(callables) -> dict|str result the grader checks.
# ---------------------------------------------------------------------------
TASKS: dict[str, tuple[str, object]] = {}
_order: list[str] = []


def task(tid: str, category: str):
    def deco(fn):
        TASKS[tid] = (category, fn)
        _order.append(tid)
        return fn
    return deco
# ---------------------------------------------------------------------------
# GENERAL TASKS
# ---------------------------------------------------------------------------
@task('g1_solve_linear', 'general')
def g1_solve_linear():
    return sympy_tool._handler({'action': 'solve', 'equations': ['2*x+5=13']})

@task('g2_solve_quadratic', 'general')
def g2_solve_quadratic():
    return sympy_tool._handler({'action': 'solve', 'equations': ['x^2-5*x+6=0']})

@task('g3_solve_system', 'general')
def g3_solve_system():
    return sympy_tool._handler({'action': 'solve', 'equations': ['2*x+y=5', 'x-y=1']})

@task('g4_diff', 'general')
def g4_diff():
    return sympy_tool._handler({'action': 'diff', 'expr': 'x**3 + 2*x'})

@task('g5_integrate', 'general')
def g5_integrate():
    return sympy_tool._handler({'action': 'integrate', 'expr': 'sin(x)'})

@task('g6_evaluate', 'general')
def g6_evaluate():
    return sympy_tool._handler({'action': 'evaluate', 'expr': 'x**2 + 1/2', 'subs': {'x': 3}})

@task('g7_factor', 'general')
def g7_factor():
    return sympy_tool._handler({'action': 'factor', 'expr': 'x**2 - 5*x + 6'})

@task('g8_simplify_pythag', 'general')
def g8_simplify_pythag():
    return sympy_tool._handler({'action': 'simplify', 'expr': 'sin(x)**2 + cos(x)**2'})

@task('g9_simplify_ratio', 'general')
def g9_simplify_ratio():
    return sympy_tool._handler({'action': 'simplify', 'expr': '(x**2-4)/(x-2)'})

@task('g10_expand', 'general')
def g10_expand():
    return sympy_tool._handler({'action': 'expand', 'expr': '(x + 1)**3'})

@task('g11_limit', 'general')
def g11_limit():
    return sympy_tool._handler({'action': 'limit', 'expr': 'sin(x)/x', 'to': '0'})

@task('g12_ode', 'general')
def g12_ode():
    return sympy_tool._handler({'action': 'ode', 'eq': 'Derivative(y(x), x) + y(x)', 'func': 'y'})

@task('g13_unit_convert_mile_km', 'general')
def g13_unit_convert_mile_km():
    return unit_tool.ACTIONS['convert'][0]({'action': 'convert', 'value': 5, 'unit': 'mile', 'to_unit': 'km'})

@task('g14_unit_convert_inch_cm', 'general')
def g14_unit_convert_inch_cm():
    return unit_tool.ACTIONS['convert'][0]({'action': 'convert', 'value': 1, 'unit': 'inch', 'to_unit': 'cm'})

@task('g15_unit_convert_string', 'general')
def g15_unit_convert_string():
    return unit_tool.ACTIONS['convert_string'][0]({'action': 'convert_string', 'expression': '120 V', 'to_unit': 'mV'})

@task('g16_unit_verify_volt', 'general')
def g16_unit_verify_volt():
    return unit_tool.ACTIONS['verify'][0]({'action': 'verify', 'expression': '10 ohm * 2 A', 'expected_dimensions': 'V'})

@task('g17_unit_verify_mismatch', 'general')
def g17_unit_verify_mismatch():
    return unit_tool.ACTIONS['verify'][0]({'action': 'verify', 'expression': '10 ohm * 2 A', 'expected_dimensions': 'A'})

EXPECTED_GENERAL = {
    'g1_solve_linear': lambda t: check('g1 value', '{x: 4}' in t, t),
    'g2_solve_quadratic': lambda t: check('g2 values', '{x: 2}' in t and '{x: 3}' in t, t),
    'g3_solve_system': lambda t: check('g3 system', '{x: 2, y: 1}' in t, t),
    'g4_diff': lambda t: check('g4 diff', '3*x**2 + 2' in t or '2 + 3*x**2' in t, t),
    'g5_integrate': lambda t: check('g5 integral', '-cos(x)' in t, t),
    'g6_evaluate': lambda t: check('g6 eval', '9.50000000000' in t, t),
    'g7_factor': lambda t: check('g7 factor', '(-2 + x)' in t or '(-3 + x)' in t, t),
    'g8_simplify_pythag': lambda t: check('g8 simplify', t.strip() == '1', t),
    'g9_simplify_ratio': lambda t: check('g9 simplify', t.strip() == '2 + x', t),
    'g10_expand': lambda t: check('g10 expand', 'x**3' in t and '3*x**2' in t and '3*x' in t, t),
    'g11_limit': lambda t: check('g11 limit', t.strip() == '1', t),
    'g12_ode': lambda t: check('g12 ode', 'exp(-x)' in t, t),
    'g13_unit_convert_mile_km': lambda t: check('g13 mile->km', '8.04672 kilometer' in t, t),
    'g14_unit_convert_inch_cm': lambda t: check('g14 inch->cm', '2.54 centimeter' in t, t),
    'g15_unit_convert_string': lambda t: check('g15 string', '120000 millivolt' in t, t),
    'g16_unit_verify_volt': lambda t: check('g16 verify V', 'dimensions match' in t and 'voltage' in t, t),
    'g17_unit_verify_mismatch': lambda t: check('g17 mismatch', 'MISMATCH' in t, t),
}
# ---------------------------------------------------------------------------
# EE TASKS
# ---------------------------------------------------------------------------
@task('e1_polar_to_rect', 'ee')
def e1_polar_to_rect():
    return phasor.polar_to_rect(5, 90)

@task('e2_rect_to_polar_34', 'ee')
def e2_rect_to_polar_34():
    return phasor.rect_to_polar(3, 4)

@task('e3_rect_to_polar_43', 'ee')
def e3_rect_to_polar_43():
    return phasor.rect_to_polar(4, 3)

@task('e4_impedance_R_only', 'ee')
def e4_impedance_R_only():
    return phasor.impedance(100, R=50)

@task('e5_impedance_RL', 'ee')
def e5_impedance_RL():
    return phasor.impedance(60, R=10, L=0.02)

@task('e6_power_unity', 'ee')
def e6_power_unity():
    return phasor.complex_power({'magnitude': 240, 'angle_deg': 0}, {'magnitude': 10, 'angle_deg': 0})

@task('e7_power_lagging', 'ee')
def e7_power_lagging():
    return phasor.complex_power({'magnitude': 240, 'angle_deg': 0}, {'magnitude': 10, 'angle_deg': -36.87})

@task('e8_pf_correction', 'ee')
def e8_pf_correction():
    return phasor.power_factor_correction(3000, 0.8, 0.95, 240, 50)

@task('e9_resonance', 'ee')
def e9_resonance():
    return phasor.resonance(10, 0.1, 1e-6)

@task('e10_decibel', 'ee')
def e10_decibel():
    return phasor.decibel(0.001, 1.0, 'amplitude')

@task('e11_rc_step_early', 'ee')
def e11_rc_step_early():
    return rc_step_response(1000, 0.001, 10, 0.005)

@task('e12_rc_step_late', 'ee')
def e12_rc_step_late():
    return rc_step_response(1000, 0.001, 10, 1.0)

@task('e13_rc_charge_time', 'ee')
def e13_rc_charge_time():
    return rc_charge_time(1000, 0.001, 0.632)

@task('e14_simulate_rc', 'ee')
def e14_simulate_rc():
    return sim.simulate_rc(1000, 0.001, 10, t_end_s=0.02, steps=100)

@task('e15_rc_steady_state', 'ee')
def e15_rc_steady_state():
    return sim.rc_steady_state(1000, 1e-6, 1.0, 100)

@task('e16_simulate_rl', 'ee')
def e16_simulate_rl():
    return sim.simulate_rl(1000, 0.1, 10, t_end_s=0.02, steps=100)

@task('e17_nodal_solve', 'ee')
def e17_nodal_solve():
    net = [
        {'type': 'voltage_source', 'from': 'a', 'to': '0', 'value': 5.0, 'id': 'V1'},
        {'type': 'resistor', 'from': 'a', 'to': 'b', 'value': 100.0, 'id': 'R1'},
        {'type': 'resistor', 'from': 'b', 'to': '0', 'value': 200.0, 'id': 'R2'},
    ]
    return nodal_solve(net)

@task('e18_superposition', 'ee')
def e18_superposition():
    net2 = [
        {'type': 'current_source', 'from': '1', 'to': '0', 'value': 1.0, 'id': 'I1'},
        {'type': 'current_source', 'from': '1', 'to': '0', 'value': 0.5, 'id': 'I2'},
        {'type': 'resistor', 'from': '1', 'to': '0', 'value': 100.0, 'id': 'R1'},
    ]
    return superposition(net2, 'R1')

@task('e19_thevenin', 'ee')
def e19_thevenin():
    net3 = [
        {'type': 'voltage_source', 'from': 'a', 'to': '0', 'value': 10.0, 'id': 'Vs'},
        {'type': 'resistor', 'from': 'a', 'to': 'b', 'value': 10.0, 'id': 'R1'},
        {'type': 'resistor', 'from': 'b', 'to': '0', 'value': 40.0, 'id': 'R2'},
    ]
    return thevenin_equivalent(net3, 'b', '0')

@task('e20_plot_sine', 'ee')
def e20_plot_sine():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        res = plot_waveform('sine', Path(tmp) / 'sine.png', amplitude=1, frequency=50, cycles=3)
        return res['summary']

@task('e21_plot_rectified', 'ee')
def e21_plot_rectified():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        res = plot_waveform('rectified', Path(tmp) / 'rect.png', amplitude=1, frequency=50, cycles=3)
        return res['summary']

EXPECTED_EE = {
    'e1_polar_to_rect': lambda t: check('e1', t.get('real') == 0.0 and t.get('imag') == 5.0, str(t)),
    'e2_rect_to_polar_34': lambda t: check('e2', near(t['magnitude'], 5) and near(t['angle_deg'], 53.130102), str(t)),
    'e3_rect_to_polar_43': lambda t: check('e3', near(t['magnitude'], 5) and near(t['angle_deg'], 36.869898), str(t)),
    'e4_impedance_R_only': lambda t: check('e4', near(t['total_impedance_ohm']['real'], 50) and near(t['total_impedance_ohm']['imag'], 0), str(t)),
    'e5_impedance_RL': lambda t: check('e5', near(t['total_impedance_ohm']['real'], 10) and near(t['total_impedance_ohm']['imag'], 7.539822), str(t)),
    'e6_power_unity': lambda t: check('e6', near(t['real_power_W'], 2400) and near(t['power_factor'], 1) and t['nature'] == 'unity', str(t)),
    'e7_power_lagging': lambda t: check('e7', near(t['power_factor'], 0.8, 1e-3) and 'inductive' in t['nature'], str(t)),
    'e8_pf_correction': lambda t: check('e8', near(t['required_reactive_power_var'], 1263.947684) and near(t['capacitance_F'], 7e-05), str(t)),
    'e9_resonance': lambda t: check('e9', near(t['resonant_frequency_hz'], 503.292121) and near(t['quality_factor'], 31.622777), str(t)),
    'e10_decibel': lambda t: check('e10', near(t['decibels'], -60.0), str(t)),
    'e11_rc_step_early': lambda t: check('e11', near(t['capacitor_voltage_V'], 0.049875) and near(t['time_constant_s'], 1.0), str(t)),
    'e12_rc_step_late': lambda t: check('e12', near(t['capacitor_voltage_V'], 6.321206) and near(t['percent_of_final'], 63.212056), str(t)),
    'e13_rc_charge_time': lambda t: check('e13', near(t['time_s'], 0.999672), str(t)),
    'e14_simulate_rc': lambda t: check('e14', near(t['final_voltage_V'], 0.198013) and near(t['max_error_vs_analytic_V'], 0.0), str(t)),
    'e15_rc_steady_state': lambda t: check('e15', near(t['corner_frequency_hz'], 159.154943) and near(t['gain_magnitude'], 0.846733) and near(t['phase_deg'], -32.141908), str(t)),
    'e16_simulate_rl': lambda t: check('e16', near(t['final_current_A'], 0.01) and near(t['tau_s'], 0.0001), str(t)),
    'e17_nodal_solve': lambda t: check('e17', near(t['node_voltages_V']['a'], 5) and near(t['node_voltages_V']['b'], 10/3), str(t)),
    'e18_superposition': lambda t: check('e18', near(t['total_current_A'], -1.5), str(t)),
    'e19_thevenin': lambda t: check('e19', near(t['v_th_V'], 8) and near(t['r_th_ohm'], 8) and near(t['i_sc_A'], 1), str(t)),
    'e20_plot_sine': lambda t: check('e20', near(t['min'], -1) and near(t['max'], 1) and t['samples'] == 601, str(t)),
    'e21_plot_rectified': lambda t: check('e21', near(t['min'], 0) and near(t['max'], 1), str(t)),
}
# ---------------------------------------------------------------------------
# STUDY TASKS
# ---------------------------------------------------------------------------
@task('s1_parse_syllabus', 'study')
def s1_parse_syllabus():
    return planner.parse_syllabus("Week 1: Linear circuits\nWeek 2: Thevenin theorem")

@task('s2_build_schedule', 'study')
def s2_build_schedule():
    topics = planner.parse_syllabus("Week 1: Linear circuits\nWeek 2: Thevenin theorem")
    return [e.as_dict() for e in planner.build_schedule(topics, start=date(2026, 1, 1))]

@task('s3_weak_topic_schedule', 'study')
def s3_weak_topic_schedule():
    return [e.as_dict() for e in planner.build_schedule(
        [{'week': 1, 'topic': 'Thevenin theorem'}], start=date(2026, 1, 1), weak_topics=['Thevenin theorem'])]

@task('s4_adapt_schedule', 'study')
def s4_adapt_schedule():
    adapted = planner.adapt_schedule(
        [{'week': 1, 'topic': 'T', 'focus': 'learn + verify (quiz after)'}], ['T'])
    return adapted[0].as_dict() if adapted else {}

@task('s5_parse_unnumbered', 'study')
def s5_parse_unnumbered():
    return planner.parse_syllabus("Alpha\nBeta")

@task('s6_chunk_hyphen_repair', 'study')
def s6_chunk_hyphen_repair():
    page = "AI Study Guide\n\nIntroduction\nConduc-\ntors conduct.\n\nSecond paragraph about resistors."
    return [c.text for c in chunking.chunk_pages([page], chunk_size=200, overlap=50)]

@task('s7_chunk_drop_repeated_header', 'study')
def s7_chunk_drop_repeated_header():
    pages = [f"Daily Header\n\nBody text number {i} about circuits." for i in range(5)]
    return [c.text for c in chunking.chunk_pages(pages, chunk_size=200, overlap=50)]

EXPECTED_STUDY = {
    's1_parse_syllabus': lambda t: check('s1', len(t) == 2 and t[0]['topic'] == 'Linear circuits' and t[1]['topic'] == 'Thevenin theorem', str(t)),
    's2_build_schedule': lambda t: check('s2', t[0]['topic'] == 'Linear circuits' and t[0]['week'] == 1 and t[0]['due_date'] == '2026-01-01', str(t)),
    's3_weak_topic_schedule': lambda t: check('s3', all(e['focus'] == 'remediate (weak topic)' for e in t if e['day_offset'] > 0), str(t)),
    's4_adapt_schedule': lambda t: check('s4', t.get('focus') == 'learn + remediate (weak topic)', str(t)),
    's5_parse_unnumbered': lambda t: check('s5', len(t) == 2 and t[0]['topic'] == 'Alpha' and t[1]['topic'] == 'Beta', str(t)),
    's6_chunk_hyphen_repair': lambda t: check('s6', any('Conductors conduct' in c for c in t), str(t)),
    's7_chunk_drop_repeated_header': lambda t: check('s7', all('Daily Header' not in c for c in t) and len(t) >= 3, str(t)),
}
# ---------------------------------------------------------------------------
# M6 INTEGRATIONS (deterministic, offline)
# ---------------------------------------------------------------------------


def _no_net(request):
    raise RuntimeError("no network in bench m6")


def _canned(tables):
    def handler(request):
        url = str(request.url)
        for prefix, (body, ct) in tables.items():
            if url.startswith(prefix):
                return Response(200, content=body, headers={"content-type": ct})
        return Response(404, text="not found")

    return MockTransport(handler)


def _dedup_count(hits):
    seen, n = set(), 0
    for h in hits:
        key = (h.doi or "").lower() or h.title.lower()
        if key not in seen:
            seen.add(key)
            n += 1
    return n


WIKI = json.dumps(
    {"query": {"pages": {"1": {"title": "Thevenin theorem",
                              "fullurl": "https://en.wikipedia.org/wiki/Thevenin_theorem",
                              "extract": "Thevenin theorem simplifies a linear network."}}}}
).encode()
CROSSREF = b'{"message":{"items":[{"title":["Crossref paper"],"DOI":"10.9101/c1","URL":"https://doi.org/10.9101/c1","published":{"date-parts":[[2021]]},"author":[{"given":"Ann","family":"Lee"}],"abstract":"A crossref abstract."}]}}'


@task('m6_web_search_chain', 'm6')
def m6_web_search_chain():
    class Fail(SearchBackend):
        name = "fail"

        def search(self, query, max_results, freshness):
            raise RuntimeError("boom")

    class Ok(SearchBackend):
        name = "ok"

        def search(self, query, max_results, freshness):
            return [WebHit("Result one", "https://example.com/one", "snippet one")]

    tmp = Path(tempfile.mkdtemp(prefix="bench_m6_"))
    try:
        store = WebStore(tmp / "web.db")
        svc = WebService(WebCfg(), store, backends=[Fail(), Ok()], transport=MockTransport(_no_net))
        return svc.search("thevenin")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@task('m6_web_fetch_direct', 'm6')
def m6_web_fetch_direct():
    tmp = Path(tempfile.mkdtemp(prefix="bench_m6_"))
    try:
        store = WebStore(tmp / "web.db")
        tables = {"https://example.com/": (b"<html><body><p>Direct works</p></body></html>", "text/html")}
        svc = WebService(WebCfg(), store, backends=[], transport=_canned(tables))
        return svc.fetch("https://example.com/")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@task('m6_web_cache_ttl', 'm6')
def m6_web_cache_ttl():
    tmp = Path(tempfile.mkdtemp(prefix="bench_m6_"))
    try:
        store = WebStore(tmp / "web.db")
        store.cache_put("fetch", "k", "v")
        return store.cache_get("fetch", "k", 3600), store.cache_get("fetch", "k", 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@task('m6_lit_crossref', 'm6')
def m6_lit_crossref():
    tmp = Path(tempfile.mkdtemp(prefix="bench_m6_"))
    try:
        store = WebStore(tmp / "web.db")
        tables = {"https://api.crossref.org/works": (CROSSREF, "application/json")}
        lit = LiteratureService(timeout=5, store=store, transport=_canned(tables))
        return lit.search("paper", "crossref", 5)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@task('m6_lit_dedup', 'm6')
def m6_lit_dedup():
    tmp = Path(tempfile.mkdtemp(prefix="bench_m6_"))
    try:
        store = WebStore(tmp / "web.db")
        tables = {"https://en.wikipedia.org/w/api.php": (WIKI, "application/json")}
        lit = LiteratureService(timeout=5, store=store, transport=_canned(tables))
        h1, _ = lit.search("thevenin", "wikipedia", 5)
        h2, _ = lit.search("thevenin", "wikipedia", 5)
        return _dedup_count(h1 + h2)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@task('m6_format_cap', 'm6')
def m6_format_cap():
    hits = [WebHit("T", "https://x", "s " * 5000) for _ in range(50)]
    return format_search_results(hits, "ddgs")


EXPECTED_M6 = {
    'm6_web_search_chain': lambda t: check('m6_web_search_chain', t[1] == 'ok' and len(t[0]) == 1 and t[0][0].title == 'Result one', str(t)),
    'm6_web_fetch_direct': lambda t: check('m6_web_fetch_direct', 'Direct works' in t and '<p>' not in t, t),
    'm6_web_cache_ttl': lambda t: check('m6_web_cache_ttl', t == ('v', None), str(t)),
    'm6_lit_crossref': lambda t: check('m6_lit_crossref', t[1] == 'crossref' and len(t[0]) == 1 and t[0][0].title == 'Crossref paper' and t[0][0].year == 2021, str(t)),
    'm6_lit_dedup': lambda t: check('m6_lit_dedup', t == 1, str(t)),
    'm6_format_cap': lambda t: check('m6_format_cap', len(t) <= 4000 and 'https://x' in t, str(t)),
}
# ---------------------------------------------------------------------------
# RUNNER
# ---------------------------------------------------------------------------
EXPECTED = {}
EXPECTED.update(EXPECTED_GENERAL)
EXPECTED.update(EXPECTED_EE)
EXPECTED.update(EXPECTED_STUDY)
EXPECTED.update(EXPECTED_M6)


def run_task(tid: str) -> None:
    category, fn = TASKS[tid]
    start = time.perf_counter()
    fail_before = FAIL
    try:
        result = fn()
        elapsed_ms = (time.perf_counter() - start) * 1000.0
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        check(f"{tid} [{category}]", False, f"raised {type(exc).__name__}: {exc}")
        return
    EXPECTED[tid](result)
    # task passed only if the grader recorded no new failures
    task_ok = FAIL == fail_before
    check(f"{tid} [{category}]", task_ok, f"{elapsed_ms:.1f} ms")


def run_all(only: str | None = None, category: str | None = None) -> None:
    ids = [t for t in _order if (only is None or t == only) and (category is None or TASKS[t][0] == category)]
    if not ids:
        print("no tasks matched")
        return
    for tid in ids:
        run_task(tid)


def write_report(path: Path) -> None:
    lines = ["# M5 benchmark results", "", f"Passed: {PASS} / {PASS + FAIL}", ""]
    by_cat: dict[str, list[tuple]] = {}
    for name, status, detail in RESULTS:
        cat = TASKS[name][0] if name in TASKS else "?"
        by_cat.setdefault(cat, []).append((name, status, detail))
    for cat in ("general", "ee", "study", "m6"):
        lines.append(f"## {cat.title()}")
        for name, status, detail in by_cat.get(cat, []):
            mark = "✅" if status == "ok" else "❌"
            lines.append(f"- {mark} {name}: {detail}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    only = sys.argv[1] if len(sys.argv) > 1 else None
    cat = sys.argv[2] if len(sys.argv) > 2 else None
    run_all(only=only, category=cat)
    report = ROOT / "eval" / "bench_m5_report.md"
    write_report(report)
    print(f"\n{PASS} passed, {FAIL} failed — report: {report}")
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
