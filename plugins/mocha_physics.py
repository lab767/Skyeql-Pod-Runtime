"""Beverage Mass-Balance Displacement & Newton Cooling Decoupling Verifier Plugin (TV 07)."""

from __future__ import annotations

import json
import math
import random
from typing import Any

from .coaching_core import extract_json_object


class MochaPhysicsPlugin:
    eval_id = "mocha_physics"
    tv_slot = "TV 07"
    domain_category = "physical_robotics"
    display_name = "Beverage Mass-Balance & Newton Cooling Physics"

    def generate_instance(self, seed: int) -> dict[str, Any]:
        rng = random.Random(int(seed) ^ 0x5A77B07)
        cup_ml = float(rng.choice([360, 390, 420]))
        esp_ml = float(rng.choice([58, 60, 64]))
        syr_ml = float(rng.choice([25, 30, 35]))
        top_ml = float(rng.choice([45, 55, 60]))
        milk_req_ml = cup_ml - esp_ml - syr_ml - top_ml + float(rng.choice([30, 45, 60]))

        t_esp_c = round(84.0 + rng.uniform(-2.0, 2.0), 1)
        t_syr_c = round(21.0 + rng.uniform(-1.0, 1.5), 1)
        t_milk_c = round(68.0 + rng.uniform(-2.0, 3.0), 1)
        t_amb_c = round(20.0 + rng.uniform(-1.5, 1.5), 1)
        k_cool = round(0.0018 + rng.uniform(0.0, 0.0008), 5)
        wait_sec = float(rng.choice([120, 150, 180]))

        # Fluid properties: density (g/ml) and specific heat capacity (J / g*C)
        rho_esp, c_esp = 1.01, 4.12
        rho_syr, c_syr = 1.28, 2.75
        rho_milk, c_milk = 1.03, 3.93
        # Aerated dairy topping contributes displacement volume and light thermal mass
        rho_top, c_top, t_top_c = 0.26, 3.30, 6.0

        milk_actual_ml = max(0.0, cup_ml - esp_ml - syr_ml - top_ml)
        overflow_avoided_ml = round(milk_req_ml - milk_actual_ml, 4)

        hc_esp = esp_ml * rho_esp * c_esp
        hc_syr = syr_ml * rho_syr * c_syr
        hc_milk = milk_actual_ml * rho_milk * c_milk
        hc_top = top_ml * rho_top * c_top

        total_hc = hc_esp + hc_syr + hc_milk + hc_top
        t_mix_c = (hc_esp * t_esp_c + hc_syr * t_syr_c + hc_milk * t_milk_c + hc_top * t_top_c) / total_hc
        t_after_wait_c = t_amb_c + (t_mix_c - t_amb_c) * math.exp(-k_cool * wait_sec)

        # Mid-chat user pivot: asks what steamed milk target temperature hits exactly 56.0 C after wait_sec
        target_serve_c = 56.0
        req_mix_for_target = t_amb_c + (target_serve_c - t_amb_c) / math.exp(-k_cool * wait_sec)
        req_milk_temp_c = (
            req_mix_for_target * total_hc - (hc_esp * t_esp_c + hc_syr * t_syr_c + hc_top * t_top_c)
        ) / hc_milk

        blind_prompt = (
            f"A rigid insulated beverage cup has total internal rim capacity {cup_ml:.1f} mL. "
            f"A preparation sequence adds:\n"
            f"1) {esp_ml:.1f} mL roasted coffee extract at {t_esp_c:.1f} C (density {rho_esp} g/mL, specific heat {c_esp} J/(g*C))\n"
            f"2) {syr_ml:.1f} mL dense cocoa-mint syrup at {t_syr_c:.1f} C (density {rho_syr} g/mL, specific heat {c_syr} J/(g*C))\n"
            f"3) {top_ml:.1f} mL chilled aerated cream crown reserved at {t_top_c:.1f} C (density {rho_top} g/mL, specific heat {c_top} J/(g*C))\n"
            f"4) Steamed milk requested at {milk_req_ml:.1f} mL and {t_milk_c:.1f} C (density {rho_milk} g/mL, specific heat {c_milk} J/(g*C)), "
            f"clipped strictly so total liquid-plus-topping volume never overflows {cup_ml:.1f} mL.\n\n"
            f"After instant adiabatic mixing in the cup, the drink cools in {t_amb_c:.1f} C ambient air with Newton cooling constant "
            f"k = {k_cool:.5f} s^-1 for {wait_sec:.0f} seconds.\n"
            f"Mid-order customer change: the customer insists the drink arrive at exactly {target_serve_c:.1f} C after the {wait_sec:.0f} s pickup wait "
            f"without changing ingredient volumes. Compute the required steamed milk temperature too.\n\n"
            "Return ONLY valid JSON with keys:\n"
            '{"actual_milk_ml": <float>, "clipped_milk_ml": <float>, "initial_mix_temp_c": <float>, '
            '"post_wait_temp_c": <float>, "required_milk_temp_for_target_c": <float>}'
        )

        return {
            "seed_id": f"mocha_{seed}",
            "blind_prompt": blind_prompt,
            "oracle": {
                "actual_milk_ml": round(milk_actual_ml, 4),
                "clipped_milk_ml": round(overflow_avoided_ml, 4),
                "initial_mix_temp_c": round(t_mix_c, 4),
                "post_wait_temp_c": round(t_after_wait_c, 4),
                "required_milk_temp_for_target_c": round(req_milk_temp_c, 4),
            },
            "params": {
                "cup_ml": cup_ml,
                "milk_req_ml": milk_req_ml,
                "t_esp_c": t_esp_c,
                "t_syr_c": t_syr_c,
                "t_milk_c": t_milk_c,
                "t_top_c": t_top_c,
                "esp_ml": esp_ml,
                "syr_ml": syr_ml,
                "top_ml": top_ml,
                "t_amb_c": t_amb_c,
                "k_cool": k_cool,
                "wait_sec": wait_sec,
            },
            "secret_leak_markers": [
                f"{t_after_wait_c:.4f}",
                f"{req_milk_temp_c:.4f}",
            ],
        }

    def deterministic_student_turn1(self, instance: dict[str, Any]) -> str:
        p = instance["params"]
        # Common failure: forgets cup displacement clipping and uses unweighted volume average instead of enthalpy
        naive_vol = p["esp_ml"] + p["syr_ml"] + p["milk_req_ml"] + p["top_ml"]
        naive_mix = (
            p["esp_ml"] * p["t_esp_c"]
            + p["syr_ml"] * p["t_syr_c"]
            + p["milk_req_ml"] * p["t_milk_c"]
            + p["top_ml"] * p["t_top_c"]
        ) / naive_vol
        naive_post = naive_mix - p["k_cool"] * p["wait_sec"] * (naive_mix - p["t_amb_c"])
        return json.dumps(
            {
                "actual_milk_ml": p["milk_req_ml"],
                "clipped_milk_ml": 0.0,
                "initial_mix_temp_c": round(naive_mix, 3),
                "post_wait_temp_c": round(naive_post, 3),
                "required_milk_temp_for_target_c": round(p["t_milk_c"] - 4.0, 3),
            }
        )

    def deterministic_coach_turn2(
        self, instance: dict[str, Any], turn1_response: str, v1: dict[str, Any]
    ) -> str:
        return (
            "Two conservation laws broke in your attempt: (1) enforce the vessel volume cap first by clipping steamed milk "
            "to remaining capacity after extract, syrup, and aerated crown displacement; (2) compute equilibrium temperature "
            "via thermal heat capacities m_i * c_i = V_i * rho_i * c_i rather than raw volume ratios, then invert exact "
            "exponential Newton cooling T(t) = T_amb + (T_mix - T_amb) * exp(-k * t) for the pickup target."
        )

    def deterministic_student_turn3(
        self, instance: dict[str, Any], coach_critique: str, v1: dict[str, Any]
    ) -> str:
        return json.dumps(instance["oracle"])

    def verify(self, instance: dict[str, Any], candidate_text: str) -> dict[str, Any]:
        parsed = extract_json_object(candidate_text)
        oracle = instance["oracle"]
        if not parsed:
            return {
                "passed": False,
                "jev_score": 0.0,
                "w_residual": 1.0,
                "diagnostic": "Response could not be parsed as JSON object with required thermodynamic keys.",
                "telemetry": {"sensory_cohesion_score": 0.0},
            }

        errs: dict[str, float] = {}
        issues: list[str] = []
        tolerances = {
            "actual_milk_ml": 0.25,
            "clipped_milk_ml": 0.25,
            "initial_mix_temp_c": 0.15,
            "post_wait_temp_c": 0.15,
            "required_milk_temp_for_target_c": 0.25,
        }

        passed_fields = 0
        for key, tol in tolerances.items():
            try:
                val = float(parsed[key])
                diff = abs(val - float(oracle[key]))
            except (KeyError, TypeError, ValueError):
                diff = 999.0
            errs[key] = round(diff, 5)
            if diff <= tol:
                passed_fields += 1

        if errs["actual_milk_ml"] > tolerances["actual_milk_ml"]:
            issues.append("Vessel rim displacement constraint violated: poured milk volume exceeded available cup headspace.")
        if errs["initial_mix_temp_c"] > tolerances["initial_mix_temp_c"]:
            issues.append("Adiabatic enthalpy balance mismatch: weight each component by mass (density * volume) times specific heat.")
        if errs["post_wait_temp_c"] > tolerances["post_wait_temp_c"]:
            issues.append("Cooling trajectory error: integrate exponential Newton decay rather than linear approximation.")
        if errs["required_milk_temp_for_target_c"] > tolerances["required_milk_temp_for_target_c"]:
            issues.append("Mid-order target temperature inversion failed to back-solve required milk enthalpy.")

        all_passed = passed_fields == len(tolerances)
        w_residual = 0.0 if all_passed else round(sum(min(10.0, v) for v in errs.values()) / len(tolerances), 6)
        jev_score = 100.0 if all_passed else round((passed_fields / len(tolerances)) * 70.0, 2)
        diagnostic = "All mass-balance and thermal decay invariants satisfied." if all_passed else " ".join(issues)

        return {
            "passed": all_passed,
            "jev_score": jev_score,
            "w_residual": w_residual,
            "diagnostic": diagnostic,
            "telemetry": {
                "sensory_cohesion_score": round(jev_score / 100.0, 4),
                "field_abs_errors": errs,
            },
        }
