"""SymPy solver tool — symbolic algebra, calculus, equations, ODEs.

This is the backbone of "verify, don't re-prompt": EE answers get checked
symbolically instead of asking the model to double-check itself.
"""

from __future__ import annotations

import sympy as sp
from sympy.parsing.sympy_parser import parse_expr

from .registry import ToolSpec

DEFAULT_VAR = "x"


def _clean(expr: str) -> str:
    # models write x^2; sympy wants x**2
    return expr.replace("^", "**").strip()


def _parse(expr: str) -> sp.Expr:
    return parse_expr(_clean(expr), evaluate=True)


def _fmt(obj) -> str:
    if isinstance(obj, list):
        if not obj:
            return "no solutions (empty result set)"
        return "\n".join(str(sp.sstr(s, order="none")) for s in obj)
    if isinstance(obj, dict):
        if not obj:
            return "no solutions (empty result set)"
        return "\n".join(f"{k} = {sp.sstr(v, order='none')}" for k, v in obj.items())
    return sp.sstr(obj, order="none")


def _solve(args: dict) -> str:
    eqs_raw = args.get("equations") or args.get("equation")
    if eqs_raw is None:
        eqs_raw = args.get("expr")
    if isinstance(eqs_raw, str):
        eqs_raw = [eqs_raw]

    eqs = []
    for e in eqs_raw:
        e = _clean(str(e))
        if "=" in e:
            lhs, rhs = e.split("=", 1)
            eqs.append(sp.Eq(_parse(lhs), _parse(rhs)))
        else:
            eqs.append(_parse(e))

    syms_raw = args.get("symbols")
    if syms_raw:
        if isinstance(syms_raw, str):
            syms_raw = [syms_raw]
        symbols = [sp.Symbol(s) for s in syms_raw]
    else:
        free: set = set()
        for e in eqs:
            free |= e.free_symbols
        symbols = sorted(free, key=str)

    if not symbols:
        # numeric-only equation: evaluate directly
        return _fmt(sp.solve(eqs))
    return _fmt(sp.solve(eqs, symbols, dict=True))


def _diff(args: dict) -> str:
    expr = _parse(args["expr"])
    var = sp.Symbol(args.get("var", DEFAULT_VAR))
    order = int(args.get("order", 1))
    return _fmt(sp.diff(expr, var, order))


def _integrate(args: dict) -> str:
    expr = _parse(args["expr"])
    var = sp.Symbol(args.get("var", DEFAULT_VAR))
    limits = args.get("limits")
    if limits and len(limits) == 2:
        return _fmt(sp.integrate(expr, (var, limits[0], limits[1])))
    return _fmt(sp.integrate(expr, var))


def _series(args: dict) -> str:
    expr = _parse(args["expr"])
    var = sp.Symbol(args.get("var", DEFAULT_VAR))
    at = _parse(str(args.get("at", 0)))
    order = int(args.get("order", 6))
    return _fmt(sp.series(expr, var, at, order).removeO())


def _limit(args: dict) -> str:
    expr = _parse(args["expr"])
    var = sp.Symbol(args.get("var", DEFAULT_VAR))
    at = _parse(str(args.get("to", "oo")))
    direction = str(args.get("direction", "+"))
    return _fmt(sp.limit(expr, var, at, direction))


def _ode(args: dict) -> str:
    """Solve an ODE. Use Derivative(y(x), x) syntax for derivatives, e.g.
    "Derivative(y(x), x) + 2*y(x) = exp(x)"."""
    raw = _clean(args["eq"])
    if "=" in raw:
        lhs, rhs = raw.split("=", 1)
        eq = sp.Eq(_parse(lhs), _parse(rhs))
    else:
        eq = _parse(raw)
    func_name = args.get("func")
    if func_name:
        y = sp.Function(func_name)(sp.Symbol("x"))
    else:
        syms = sorted(eq.free_symbols, key=str)
        y = sp.Function(str(syms[0]))(sp.Symbol("x")) if syms else None
    return _fmt(sp.dsolve(eq, y))


def _evaluate(args: dict) -> str:
    expr = _parse(args["expr"])
    subs = args.get("subs") or {}
    if subs:
        subs = {sp.Symbol(k): _parse(str(v)) for k, v in subs.items()}
        expr = expr.subs(subs)
    digits = int(args.get("digits", 12))
    return str(expr.evalf(digits))


ACTIONS = {
    "solve": (_solve, "Solve equation(s) for symbols. Args: equations (str or list, '2*x+5=13' style), symbols (optional list)."),
    "diff": (_diff, "Differentiate. Args: expr, var (default 'x'), order (default 1)."),
    "integrate": (_integrate, "Integrate. Args: expr, var, optional limits [a,b] for definite."),
    "series": (_series, "Taylor series. Args: expr, var, at (default 0), order (default 6)."),
    "limit": (_limit, "Limit. Args: expr, var, to (default 'oo'), direction ('+' or '-')."),
    "ode": (_ode, "Solve ODE. Args: eq (use Derivative(y(x), x) syntax), func (optional, e.g. 'y')."),
    "evaluate": (_evaluate, "Numeric evaluation with subs. Args: expr, subs (optional dict), digits (default 12)."),
    "simplify": (lambda a: _fmt(sp.simplify(_parse(a["expr"]))), "Simplify. Args: expr."),
    "expand": (lambda a: _fmt(sp.expand(_parse(a["expr"]))), "Expand. Args: expr."),
    "factor": (lambda a: _fmt(sp.factor(_parse(a["expr"]))), "Factor. Args: expr."),
}


def _handler(args: dict) -> str:
    action = args.get("action", "solve")
    fn = ACTIONS.get(action)
    if fn is None:
        return f"ERROR: unknown action '{action}'. Use one of: {', '.join(ACTIONS)}"
    return fn[0](args)


SPEC = ToolSpec(
    name="sympy_solver",
    description=(
        "Symbolic mathematics via SymPy. Use for algebra, calculus, equation "
        "solving, series, limits, and ODEs — the authoritative way to verify "
        "math answers. Write powers as x**2 (x^2 is also accepted)."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": list(ACTIONS),
                "description": "Which operation to perform.",
            },
            "expr": {"type": "string", "description": "Mathematical expression."},
            "equations": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Equations to solve, e.g. ['2*x+5=13', 'x*y=6'].",
            },
            "symbols": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Symbols to solve for (optional; inferred if omitted).",
            },
            "var": {"type": "string", "description": "Variable (default 'x')."},
            "order": {"type": "integer", "description": "Derivative order / series order."},
            "limits": {
                "type": "array",
                "items": {"type": ["string", "number"]},
                "description": "Definite integral limits [a, b].",
            },
            "at": {"type": ["string", "number"], "description": "Expansion point for series."},
            "to": {"type": ["string", "number"], "description": "Limit target."},
            "eq": {"type": "string", "description": "ODE (for action='ode')."},
            "func": {"type": "string", "description": "Unknown function name for ODE, e.g. 'y'."},
            "subs": {"type": "object", "description": "Substitution dict for evaluate."},
            "digits": {"type": "integer", "description": "Significant digits for evaluate."},
        },
        "required": ["action"],
    },
    handler=_handler,
)


def action_docs() -> dict[str, str]:
    return {name: doc for name, (_, doc) in ACTIONS.items()}
