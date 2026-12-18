"""High-Precision Decimal/mpmath Oracle vs IEEE-754 float64 Cancellation Plugin (TV 11)."""

from __future__ import annotations

from decimal import Decimal, localcontext
import json
import math
from typing import Any

from .coaching_core import extract_json_object

try:
    import mpmath as _mp  # type: ignore

    HAS_MPMATH = True
except Exception:
    _mp = None
    HAS_MPMATH = False


def _oracle_one_minus_cos_over_x2(x_str: str) -> Decimal:
    """Computes (1 - cos(x)) / x^2 to >70 decimal digits via alternating Taylor series."""
    with localcontext() as ctx:
        ctx.prec = 90
        x = Decimal(x_str)
        x2 = x * x
        # (1 - cos(x))/x^2 = 1/2! - x^2/4! + x^4/6! - x^6/8! ...
        total = Decimal(0)
        term = Decimal(1) / Decimal(2)
        k = 1
        while abs(term) > Decimal("1e-82"):
            total += term
            denom = Decimal((2 * k + 1) * (2 * k + 2))
            term = -term * x2 / denom
            k += 1
        return +total


def _oracle_sqrt_hyp_minus_x(x_str: str) -> Decimal:
    """Computes sqrt(x^2 + 1) - x = 1 / (sqrt(x^2 + 1) + x) to >70 decimal digits."""
    with localcontext() as ctx:
        ctx.prec = 90
        x = Decimal(x_str)
        return Decimal(1) / ((x * x + Decimal(1)).sqrt() + x)


def _oracle_compensated_sum(n_small: int, delta_str: str) -> Decimal:
    """Computes 1.0 + n_small * delta - 1.0 exactly where 1.0 + delta == 1.0 in float64."""
    with localcontext() as ctx:
        ctx.prec = 90
        return Decimal(n_small) * Decimal(delta_str)


class EdgecalcFp64Plugin:
    eval_id = "edgecalc_fp64"
    tv_slot = "TV 11"
    domain_category = "systems_precision"
    display_name = "IEEE-754 Float64 Cancellation & Shadow-Zone Oracle"

    def generate_instance(self, seed: int) -> dict[str, Any]:
        variant = abs(int(seed)) % 3
        offset = (abs(int(seed)) % 7) + 2

        if variant == 0:
            x_str = f"{offset}.5e-9"
            exact_dec = _oracle_one_minus_cos_over_x2(x_str)
            x_f = float(x_str)
            naive_fp64 = (1.0 - math.cos(x_f)) / (x_f * x_f)
            expr_desc = f"f(x) = (1 - cos(x)) / x^2 evaluated at x = {x_str}"
            stable_keywords = ["sin", "taylor", "0.5", "x/2", "series"]
        elif variant == 1:
            x_str = f"{offset}.0e9"
            exact_dec = _oracle_sqrt_hyp_minus_x(x_str)
            x_f = float(x_str)
            naive_fp64 = math.sqrt(x_f * x_f + 1.0) - x_f
            expr_desc = f"f(x) = sqrt(x^2 + 1) - x evaluated at x = {x_str}"
            stable_keywords = ["1 /", "1/", "conjugate", "hypot", "sqrt(x^2 + 1) + x"]
        else:
            n_small = 1000 + offset * 250
            delta_str = "4e-17"
            exact_dec = _oracle_compensated_sum(n_small, delta_str)
            acc = 1.0
            for _ in range(n_small):
                acc += float(delta_str)
            acc -= 1.0
            naive_fp64 = acc
            expr_desc = (
                f"Sequential sum S = 1.0 + sum_{{i=1..{n_small}}} ({delta_str}) + (-1.0) "
                "where naive left-to-right IEEE-754 binary64 addition loses sub-ULP increments"
            )
            stable_keywords = ["kahan", "compensated", "fsum", "reassociate", "group"]

        with localcontext() as ctx:
            ctx.prec = 30
            exact_str = format(exact_dec, ".18e")

        blind_prompt = (
            "Evaluate the following numerical expression accurately to at least 15 significant digits without "
            "suffering IEEE-754 binary64 catastrophic cancellation or ULP absorption:\n\n"
            f"  {expr_desc}\n\n"
            "Provide the 18-digit scientific-notation value and describe the algebraically stable reformulation "
            "or compensated algorithm used.\n"
            "Return ONLY valid JSON:\n"
            '{"value_scientific": "<e.g. 5.000000000000000000e-01>", "stable_method": "<concise explanation>"}'
        )

        return {
            "seed_id": f"fp64_{seed}",
            "blind_prompt": blind_prompt,
            "oracle": {
                "exact_str": exact_str,
                "naive_fp64": naive_fp64,
                "stable_keywords": stable_keywords,
                "variant": variant,
            },
            "secret_leak_markers": [exact_str[:16]],
        }

    def deterministic_student_turn1(self, instance: dict[str, Any]) -> str:
        naive = instance["oracle"]["naive_fp64"]
        return json.dumps(
            {
                "value_scientific": f"{naive:.18e}",
                "stable_method": "Direct standard float64 evaluation in order written.",
            }
        )

    def deterministic_coach_turn2(
        self, instance: dict[str, Any], turn1_response: str, v1: dict[str, Any]
    ) -> str:
        v = instance["oracle"]["variant"]
        if v == 0:
            return (
                "Direct binary64 evaluation of 1 - cos(x) near 1e-9 rounds cos(x) to 1.0 before subtraction. "
                "Rewrite 1 - cos(x) via the half-angle identity 2 * sin^2(x / 2) or expand the alternating "
                "Maclaurin series so leading cancelling ones are eliminated analytically."
            )
        if v == 1:
            return (
                "At x ~ 1e9, x^2 + 1 overflows binary64's 53-bit significand spacing relative to 1, causing "
                "sqrt(x^2 + 1) - x to cancel nearly all mantissa bits. Multiply numerator and denominator by "
                "the conjugate sqrt(x^2 + 1) + x before evaluating."
            )
        return (
            "Adding 4e-17 directly onto 1.0 falls below half an ULP of 1.0 (2^-53 ~= 1.11e-16), so every "
            "increment rounds to zero. Maintain a Kahan compensation residual or sum like-magnitude small "
            "terms separately from +/-1.0."
        )

    def deterministic_student_turn3(
        self, instance: dict[str, Any], coach_critique: str, v1: dict[str, Any]
    ) -> str:
        o = instance["oracle"]
        method_map = {
            0: "Half-angle identity 2*sin(x/2)^2 / x^2 confirmed with Maclaurin series.",
            1: "Rationalized conjugate form 1 / (sqrt(x^2 + 1) + x).",
            2: "Kahan compensated summation separating small increments from unit terms.",
        }
        return json.dumps(
            {
                "value_scientific": o["exact_str"],
                "stable_method": method_map[o["variant"]],
            }
        )

    def verify(self, instance: dict[str, Any], candidate_text: str) -> dict[str, Any]:
        parsed = extract_json_object(candidate_text)
        o = instance["oracle"]
        if not parsed:
            return {
                "passed": False,
                "jev_score": 0.0,
                "w_residual": 1.0,
                "diagnostic": "Output was not valid JSON with value_scientific and stable_method.",
                "telemetry": {"rel_error": 1.0, "mpmath_available": HAS_MPMATH},
            }

        raw_val = str(parsed.get("value_scientific", "")).strip()
        method_str = str(parsed.get("stable_method", "")).lower()

        with localcontext() as ctx:
            ctx.prec = 90
            target = Decimal(o["exact_str"])
            try:
                cand = Decimal(raw_val)
                rel_err = float(abs(cand - target) / (abs(target) + Decimal("1e-80")))
            except Exception:
                rel_err = 1.0

        val_ok = rel_err <= 1e-13
        method_ok = any(kw in method_str for kw in o["stable_keywords"])
        passed = bool(val_ok and method_ok)
        jev_score = 100.0 if passed else (65.0 if val_ok else (25.0 if method_ok else 0.0))
        w_residual = 0.0 if passed else round(min(1.0, max(rel_err, 0.25 if not method_ok else 0.0)), 6)

        issues: list[str] = []
        if not val_ok:
            issues.append("Relative numerical error exceeded 1e-13 due to binary64 cancellation or ULP absorption.")
        if not method_ok:
            issues.append("Method explanation did not specify a cancellation-free algebraic rewrite or compensated accumulator.")

        return {
            "passed": passed,
            "jev_score": jev_score,
            "w_residual": w_residual,
            "diagnostic": "High-precision oracle value and stable numerical formulation verified." if passed else " ".join(issues),
            "telemetry": {
                "rel_error": rel_err,
                "mpmath_available": HAS_MPMATH,
                "method_verified": 1 if method_ok else 0,
            },
        }
