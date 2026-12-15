from __future__ import annotations

import random
import re
import threading
from dataclasses import dataclass
from pathlib import Path

import sympy
from sympy.logic.boolalg import BooleanFalse, BooleanTrue

from solution_videos.model import Part

TOL = 1e-9
TRIALS = 3
SOLVE_TIMEOUT = 5.0  # seconds per sympy.solve call

# Names that keep their sympy meaning; every other identifier becomes a Symbol.
_SYMPY_NAMES = {
    "Eq", "Ne", "Lt", "Le", "Gt", "Ge", "sqrt", "sin", "cos", "tan", "asin",
    "acos", "atan", "log", "ln", "exp", "pi", "E", "Abs", "Rational", "oo",
    "diff", "Derivative", "simplify", "Symbol",
}
_IDENT = re.compile(r"[A-Za-z_]\w*")


@dataclass
class Issue:
    index: int
    official: bool
    message: str


class InsertedStepError(Exception):
    pass


class SolverGaveUp(Exception):
    """sympy.solve timed out or cannot handle the equation: unknown, not "wrong"."""


def _solve(expr, var):
    """sympy.solve in a daemon thread, abandoned after SOLVE_TIMEOUT seconds."""
    box: dict = {}

    def work() -> None:
        try:
            box["value"] = sympy.solve(expr, var)
        except Exception as e:  # handed back to the caller
            box["error"] = e

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(SOLVE_TIMEOUT)
    if worker.is_alive():
        raise SolverGaveUp("timeout")
    if "error" in box:
        if isinstance(box["error"], NotImplementedError):
            raise SolverGaveUp(str(box["error"]) or "not implemented")
        raise box["error"]
    return box["value"]


def _parse(text: str):
    names = {n: sympy.Symbol(n) for n in _IDENT.findall(text) if n not in _SYMPY_NAMES}
    return sympy.sympify(text, locals=names)


def _given_subs(givens: list[str]) -> dict:
    subs = {}
    for g in givens:
        eq = _parse(g)
        if not isinstance(eq, sympy.Equality) or not isinstance(eq.lhs, sympy.Symbol):
            raise ValueError(f"given must be Eq(symbol, expr): {g}")
        subs[eq.lhs] = eq.rhs
    return subs


def _apply(expr, subs: dict):
    return expr.subs(subs) if subs else expr


def _solution_set(expr, var):
    """Return "ALL", or a list of complex solutions of expr for var."""
    if isinstance(expr, BooleanTrue) or expr is True:
        return "ALL"
    if isinstance(expr, BooleanFalse) or expr is False:
        return []
    if var not in expr.free_symbols:
        return "ALL" if _truth(expr) else []
    return [complex(sympy.N(s)) for s in _solve(expr, var)]


def _truth(expr) -> bool:
    if isinstance(expr, BooleanTrue) or expr is True:
        return True
    if isinstance(expr, BooleanFalse) or expr is False:
        return False
    if isinstance(expr, sympy.Equality):
        return sympy.simplify(expr.lhs - expr.rhs) == 0
    try:
        return bool(sympy.simplify(expr))
    except TypeError:
        return False


def _same_set(a, b) -> bool:
    if a == "ALL" or b == "ALL":
        return a == b
    return all(any(abs(x - y) <= TOL for y in b) for x in a) and \
        all(any(abs(x - y) <= TOL for y in a) for x in b)


def equivalent(prev: str, new: str, givens: list[str], solve_for: str) -> bool:
    subs = _given_subs(givens)
    var = sympy.Symbol(solve_for)
    a = _apply(_parse(prev), subs)
    b = _apply(_parse(new), subs)
    if isinstance(a, sympy.Equality) and isinstance(b, sympy.Equality):
        if sympy.simplify((a.lhs - a.rhs) - (b.lhs - b.rhs)) == 0:
            return True  # same residual: trivially the same solution set
    free_a = getattr(a, "free_symbols", set())
    free_b = getattr(b, "free_symbols", set())
    free = free_a | free_b
    if var not in free:
        if not free:
            return _truth(a) == _truth(b)
        # No solve_for: solve for one shared free symbol instead.
        shared = free_a & free_b or free
        var = min(shared, key=lambda s: s.name)
    others = sorted(free - {var}, key=lambda s: s.name)
    rng = random.Random(0)
    for _ in range(TRIALS):
        values = {s: sympy.Rational(rng.uniform(1, 9)) for s in others}
        try:
            sa = _solution_set(_apply(a, values), var)
            sb = _solution_set(_apply(b, values), var)
        except (TypeError, ValueError):
            return False
        if not _same_set(sa, sb):
            return False
    return True


def holds(fact: str, givens: list[str]) -> bool:
    return _truth(_apply(_parse(fact), _given_subs(givens)))


def check_part(part: Part) -> list[Issue]:
    issues: list[Issue] = []
    prev: str | None = None
    for i, step in enumerate(part.steps):
        if step.kind == "none":
            continue
        if step.sym is None:
            issues.append(Issue(i, step.official, f"{step.kind} step has no sym"))
            continue
        try:
            _parse(step.sym)
        except Exception as e:  # malformed sym: one issue, and it never becomes `prev`
            issues.append(Issue(i, step.official, f"could not check: {e}"))
            continue
        try:
            if step.kind == "fact":
                if not holds(step.sym, part.givens):
                    issues.append(Issue(i, step.official, f"fact does not hold: {step.sym}"))
            elif step.kind == "equiv":
                if prev is None:
                    _parse(step.sym)
                elif not equivalent(prev, step.sym, part.givens, part.solve_for):
                    issues.append(Issue(i, step.official,
                                        f"not equivalent to previous line: {prev} -> {step.sym}"))
        except SolverGaveUp as e:
            issues.append(Issue(i, step.official, f"could not check (solver): {e}"))
        except Exception as e:  # sympy failure
            issues.append(Issue(i, step.official, f"could not check: {e}"))
        if step.kind == "equiv":
            prev = step.sym
    return issues


def enforce(part: Part, review_path: Path) -> list[Issue]:
    issues = check_part(part)
    inserted = [iss for iss in issues if not iss.official]
    if inserted:
        lines = "; ".join(f"step {iss.index}: {iss.message}" for iss in inserted)
        raise InsertedStepError(f"Q{part.question}{part.part} inserted steps fail: {lines}")
    official = [iss for iss in issues if iss.official]
    _rewrite_review(Path(review_path), part, official)
    return official


def _rewrite_review(review_path: Path, part: Part, official: list[Issue]) -> None:
    """Replace this part's lines in review.md, so reruns never duplicate them."""
    prefix = f"- Q{part.question}{part.part} "
    old = review_path.read_text(encoding="utf-8").splitlines() if review_path.exists() else []
    kept = [line for line in old if not line.startswith(prefix)]
    new = [f"{prefix}step {iss.index}: {' '.join(iss.message.split())}" for iss in official]
    if not kept and not new:
        return
    review_path.parent.mkdir(parents=True, exist_ok=True)
    review_path.write_text("\n".join(kept + new) + "\n", encoding="utf-8")
