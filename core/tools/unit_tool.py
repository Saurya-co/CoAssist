"""Unit checking and conversion via pint — free error detection for EE.

Every numeric answer can be dimension-checked here: inconsistent units
(adding volts to amperes) raise before they reach the student.

pint 0.26 notes:
- dimensionality prints base dimensions (`[mass] * [length] ** 2 / ...`), so we
  add a friendly reverse-lookup (voltage, current, ...) for readable output.
- `expected_dimensions` accepts unit expressions ("V", "A*ohm") or
  base-dimension strings ("[length] ** 2 / [time]").
"""

from __future__ import annotations

import pint

from .registry import ToolSpec

ureg = pint.UnitRegistry()
Q_ = ureg.Quantity

# Common EE/physics dimensions, checked in order (first match wins).
_FRIENDLY = [
    ("V", "voltage"),
    ("A", "current"),
    ("ohm", "resistance"),
    ("S", "conductance"),
    ("F", "capacitance"),
    ("H", "inductance"),
    ("W", "power"),
    ("J", "energy"),
    ("Hz", "frequency"),
    ("C", "charge"),
    ("T", "magnetic flux density"),
    ("Wb", "magnetic flux"),
    ("N", "force"),
    ("Pa", "pressure"),
    ("m", "length"),
    ("kg", "mass"),
    ("s", "time"),
    ("K", "temperature"),
    ("m/s", "speed"),
    ("m/s^2", "acceleration"),
]

_BASE_DIM_TO_UNIT = {
    "[mass]": "kilogram",
    "[length]": "meter",
    "[time]": "second",
    "[current]": "ampere",
    "[temperature]": "kelvin",
    "[amount]": "mol",
    "[luminosity]": "candela",
}


def _friendly_dims(q: pint.Quantity) -> str:
    """Human-readable dimension name, falling back to base dimensions."""
    if not q.dimensionality:
        return "dimensionless"
    for unit, name in _FRIENDLY:
        if Q_(1, unit).dimensionality == q.dimensionality:
            return name
    return str(q.dimensionality)


def _parse_dims(text: str) -> pint.Quantity:
    """Parse expected dimensions from a unit or base-dimension expression."""
    s = text.strip()
    if "[" in s:  # dimension style: rewrite [length] -> meter, etc.
        for dim, unit in _BASE_DIM_TO_UNIT.items():
            s = s.replace(dim, unit)
    return Q_(1, s)


def _q(expr_or_value, unit: str | None = None) -> pint.Quantity:
    if isinstance(expr_or_value, (int, float)):
        return Q_(expr_or_value, unit or "")
    s = str(expr_or_value).strip()
    if unit:  # plain number given as string, e.g. value="120", unit="A*ohm"
        try:
            return Q_(float(s), unit)
        except ValueError:
            pass  # value already contains its own units
    return Q_(s)


def _convert(args: dict) -> str:
    q = _q(args["value"], args.get("unit"))
    target = args["to_unit"]
    out = q.to(target)
    return f"{out.magnitude:g} {out.units}"


def _check(args: dict) -> str:
    """Evaluate an expression with units and report its dimensions."""
    expr = str(args["expression"]).strip()
    q = ureg.parse_expression(expr)
    return f"result: {q.magnitude:g} {q.units}   dimensions: {_friendly_dims(q)}"


def _verify(args: dict) -> str:
    """Check an expression against expected dimensions.

    expected_dimensions: unit style ('V', 'A*ohm') or base-dimension style
    ('[length] ** 2 / [time]').
    """
    expr = str(args["expression"]).strip()
    q = ureg.parse_expression(expr)
    expected = args.get("expected_dimensions")
    if expected:
        try:
            want_q = _parse_dims(str(expected))
            want = want_q.dimensionality
        except (pint.DimensionalityError, pint.UndefinedUnitError, ValueError):
            return (
                f"ERROR: cannot parse expected_dimensions {expected!r}. "
                "Use a unit expression like 'V', 'W', 'A*ohm'."
            )
        got = q.dimensionality
        if got != want:
            return (
                f"MISMATCH: '{expr}' is {_friendly_dims(q)} "
                f"({got}), expected {_friendly_dims(want_q)} ({want}). "
                f"Value = {q.magnitude:g} {q.units}"
            )
        return f"OK: {q.magnitude:g} {q.units}  dimensions match ({_friendly_dims(q)})"
    return f"dimensions: {_friendly_dims(q)}   value: {q.magnitude:g} {q.units}"


def _convert_string(args: dict) -> str:
    """Convert a quantity given as a string with its own unit: '120 V' -> mV."""
    q = ureg.parse_expression(str(args["expression"]).strip())
    out = q.to(args["to_unit"])
    return f"{out.magnitude:g} {out.units}"


ACTIONS = {
    "convert": (_convert, "Convert between units. Args: value (number), unit (from, optional), to_unit."),
    "convert_string": (_convert_string, "Convert a unit expression. Args: expression ('120 V'), to_unit ('mV')."),
    "check": (_check, "Evaluate an expression with units and report dimensions. Args: expression ('10 ohm * 2 A')."),
    "verify": (_verify, "Check an expression against expected dimensions. Args: expression, expected_dimensions ('V')."),
}


def _handler(args: dict) -> str:
    action = args.get("action", "check")
    fn = ACTIONS.get(action)
    if fn is None:
        return f"ERROR: unknown action '{action}'. Use one of: {', '.join(ACTIONS)}"
    try:
        return fn[0](args)
    except pint.DimensionalityError as exc:
        return f"UNIT ERROR: {exc}"
    except (pint.UndefinedUnitError, ValueError, AttributeError) as exc:
        return f"ERROR: {exc}"


SPEC = ToolSpec(
    name="unit_check",
    description=(
        "Unit checking and conversion via pint. Use for EVERY numeric answer "
        "in physics/EE: convert units, evaluate expressions with units, and "
        "verify dimensional consistency (catches unit mistakes for free). "
        "Dimensions are expressed as units, e.g. 'V' for voltage."
    ),
    parameters={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": list(ACTIONS),
                "description": "Which operation to perform.",
            },
            "value": {"type": ["number", "string"], "description": "Numeric value or quantity for convert."},
            "unit": {"type": "string", "description": "Source unit for convert (e.g. 'V')."},
            "to_unit": {"type": "string", "description": "Target unit (e.g. 'mV')."},
            "expression": {"type": "string", "description": "Unit expression (e.g. '10 ohm * 2 A')."},
            "expected_dimensions": {
                "type": "string",
                "description": "Expected dimensions for verify (e.g. 'V' or 'A*ohm').",
            },
        },
        "required": ["action"],
    },
    handler=_handler,
)
