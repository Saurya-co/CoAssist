"""Boolean logic via sympy.

Truth tables, K-map-style minimization (SOP/POS) and Boolean simplification.
sympy is already a hard dependency of this project.
"""

from __future__ import annotations

from itertools import product

import re
from sympy import symbols
from sympy.logic import boolalg
from sympy.logic.boolalg import SOPform, POSform, simplify_logic
from sympy.parsing.sympy_parser import parse_expr


def _prep_bool(expression: str) -> str:
    """Convert Python boolean syntax (and/or/~ parens) to sympy operators."""
    text = expression.replace(" and ", " & ").replace(" or ", " | ")
    return text


def _symbols(names: list[str]):
    return symbols(names)


def _eval_expr(expr, syms: list, assignment: dict) -> bool:
    return bool(bool(expr.subs(assignment)))


def simplify(expression: str, form: str = "dnf") -> dict:
    """Simplify a Boolean expression. form: dnf (SOP) or cnf (POS)."""
    expr = parse_expr(_prep_bool(expression))
    syms = sorted(expr.free_symbols, key=lambda s: s.name)
    result = simplify_logic(expr, form=form)
    return {
        "expression": expression,
        "form": form,
        "simplified": str(result),
        "variables": [s.name for s in syms],
    }


def truth_table(expression: str) -> dict:
    """Full truth table for a Boolean expression."""
    expr = parse_expr(_prep_bool(expression))
    syms = sorted(expr.free_symbols, key=lambda s: s.name)
    rows = []
    for combo in product([0, 1], repeat=len(syms)):
        assignment = dict(zip(syms, combo))
        out = _eval_expr(expr, syms, assignment)
        rows.append({s.name: int(v) for s, v in assignment.items()} | {"out": int(out)})
    return {
        "expression": expression,
        "variables": [s.name for s in syms],
        "rows": rows,
    }


def sop(variables: list[str], minterms: list[int], dontcares: list[int] | None = None) -> dict:
    """Sum-of-products minimization (K-map style) from minterm indices."""
    dc = dontcares or []
    syms = _symbols(variables)
    result = SOPform(syms, minterms, dc)
    return {
        "variables": variables,
        "minterms": minterms,
        "dontcares": dc,
        "sop": str(result),
    }


def pos(variables: list[str], maxterms: list[int], dontcares: list[int] | None = None) -> dict:
    """Product-of-sums minimization from maxterm indices."""
    dc = dontcares or []
    syms = _symbols(variables)
    result = POSform(syms, maxterms, dc)
    return {
        "variables": variables,
        "maxterms": maxterms,
        "dontcares": dc,
        "pos": str(result),
    }


def kmap(variables: list[str], minterms: list[int], dontcares: list[int] | None = None) -> dict:
    """K-map minimization — alias of SOP (minimal SOP cover)."""
    return sop(variables, minterms, dontcares)
