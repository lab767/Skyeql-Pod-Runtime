"""Gradient Curvature & Clean-Descent Anchor Classification Verifier Plugin (TV 09)."""

from __future__ import annotations

import json
import math
import random
from typing import Any

from .coaching_core import extract_json_object


class SaifFimDsrPlugin:
    eval_id = "saif_fim_dsr"
    tv_slot = "TV 09"
    domain_category = "training_physics"
    display_name = "Gradient Fisher Trace & Anchor Retention Classifier"

    def generate_instance(self, seed: int) -> dict[str, Any]:
        rng = random.Random(int(seed) ^ 0x9F11A3)
        # Clean validation descent direction (4D micro-layer parameter gradient)
        g_val = [round(rng.uniform(0.4, 1.1), 4) for _ in range(4)]
        g_val_norm = math.sqrt(sum(x * x for x in g_val))

        samples: list[dict[str, Any]] = []
        expected_labels: dict[str, str] = {}
        retain_ids: list[str] = []

        specs = [
            ("sample_A", "structural_anchor"),
            ("sample_B", "corrupted_outlier"),
            ("sample_C", "redundant_easy"),
            ("sample_D", "structural_anchor"),
            ("sample_E", "corrupted_outlier"),
        ]
        rng.shuffle(specs)

        for sid, kind in specs:
            if kind == "structural_anchor":
                scale = rng.uniform(2.8, 3.8)
                grad = [round(x * scale + rng.uniform(-0.08, 0.08), 4) for x in g_val]
            elif kind == "corrupted_outlier":
                scale = rng.uniform(3.0, 4.2)
                grad = [round(-x * scale + rng.uniform(-0.15, 0.15), 4) for x in g_val]
            else:
                scale = rng.uniform(0.05, 0.12)
                grad = [round(x * scale + rng.uniform(-0.01, 0.01), 4) for x in g_val]

            fim_trace = sum(x * x for x in grad)
            dot_val = sum(a * b for a, b in zip(grad, g_val))
            cos_align = dot_val / (math.sqrt(fim_trace) * g_val_norm + 1e-12)
            samples.append(
                {
                    "id": sid,
                    "grad": grad,
                    "fim_trace": round(fim_trace, 4),
                    "val_cosine": round(cos_align, 4),
                }
            )
            expected_labels[sid] = kind
            if kind in ("structural_anchor", "redundant_easy"):
                retain_ids.append(sid)

        retain_ids.sort()
        public_rows = [{"id": s["id"], "grad": s["grad"]} for s in samples]

        blind_prompt = (
            "You are filtering a mini-batch of 5 training examples for a 4-parameter model layer.\n"
            f"Clean holdout descent reference gradient g_ref = {json.dumps(g_val)}.\n"
            f"Candidate per-example gradients: {json.dumps(public_rows)}.\n\n"
            "Classify each candidate example using both its empirical gradient squared-norm magnitude ||g_i||_2^2 "
            "and its directional cosine alignment with g_ref:\n"
            "- 'structural_anchor': high gradient energy (||g_i||_2^2 >= 8.0) AND positive alignment with g_ref (cos >= 0.70)\n"
            "- 'corrupted_outlier': high gradient energy (||g_i||_2^2 >= 8.0) AND negative alignment with g_ref (cos <= -0.50)\n"
            "- 'redundant_easy': low gradient energy (||g_i||_2^2 < 1.0)\n\n"
            "Retain all non-corrupted examples (sorted alphabetically by id).\n"
            "Return ONLY valid JSON:\n"
            '{"classifications": {"sample_A": "...", ...}, "retain_ids": ["..."]}'
        )

        return {
            "seed_id": f"anchor_{seed}",
            "blind_prompt": blind_prompt,
            "oracle": {
                "classifications": expected_labels,
                "retain_ids": retain_ids,
                "sample_stats": samples,
            },
            "secret_leak_markers": [json.dumps(expected_labels, sort_keys=True)],
        }

    def deterministic_student_turn1(self, instance: dict[str, Any]) -> str:
        # Classic failure mode: clips ALL high-norm samples as outliers, destroying rare structural anchors!
        wrong_cls: dict[str, str] = {}
        retain: list[str] = []
        for s in instance["oracle"]["sample_stats"]:
            if s["fim_trace"] >= 8.0:
                wrong_cls[s["id"]] = "corrupted_outlier"
            else:
                wrong_cls[s["id"]] = "redundant_easy"
                retain.append(s["id"])
        retain.sort()
        return json.dumps({"classifications": wrong_cls, "retain_ids": retain})

    def deterministic_coach_turn2(
        self, instance: dict[str, Any], turn1_response: str, v1: dict[str, Any]
    ) -> str:
        return (
            "Do not threshold solely on gradient L2 norm: both rare high-leverage structural examples and mislabeled "
            "outliers produce large ||g_i||_2^2 spikes. Compute the inner product g_i . g_ref for every high-energy "
            "example so positively aligned anchors stay in retain_ids while opposing gradients are quarantined."
        )

    def deterministic_student_turn3(
        self, instance: dict[str, Any], coach_critique: str, v1: dict[str, Any]
    ) -> str:
        return json.dumps(
            {
                "classifications": instance["oracle"]["classifications"],
                "retain_ids": instance["oracle"]["retain_ids"],
            }
        )

    def verify(self, instance: dict[str, Any], candidate_text: str) -> dict[str, Any]:
        parsed = extract_json_object(candidate_text)
        oracle = instance["oracle"]
        if not parsed:
            return {
                "passed": False,
                "jev_score": 0.0,
                "w_residual": 1.0,
                "diagnostic": "Output must be valid JSON containing classifications and retain_ids.",
                "telemetry": {"anchor_recall": 0.0},
            }

        cand_cls = parsed.get("classifications") or {}
        cand_retain = sorted(str(x) for x in (parsed.get("retain_ids") or []))
        exp_cls = oracle["classifications"]
        exp_retain = oracle["retain_ids"]

        correct_cls = sum(1 for k, v in exp_cls.items() if str(cand_cls.get(k, "")) == v)
        anchors = [k for k, v in exp_cls.items() if v == "structural_anchor"]
        anchors_kept = sum(1 for k in anchors if k in cand_retain and str(cand_cls.get(k, "")) == "structural_anchor")
        retain_exact = cand_retain == exp_retain

        passed = (correct_cls == len(exp_cls)) and retain_exact
        jev_score = 100.0 if passed else round((correct_cls / len(exp_cls)) * 60.0 + (20.0 if retain_exact else 0.0), 2)
        w_residual = 0.0 if passed else round(1.0 - (jev_score / 100.0), 4)

        diag_parts: list[str] = []
        if anchors_kept < len(anchors):
            diag_parts.append("High-energy positively aligned anchor examples were misclassified or dropped by norm-only clipping.")
        if not retain_exact:
            diag_parts.append("Retained subset does not match the clean-aligned example set.")

        return {
            "passed": passed,
            "jev_score": jev_score,
            "w_residual": w_residual,
            "diagnostic": "All gradient-energy and directional alignment labels verified." if passed else " ".join(diag_parts),
            "telemetry": {
                "classification_accuracy": round(correct_cls / len(exp_cls), 4),
                "anchor_recall": round(anchors_kept / max(1, len(anchors)), 4),
                "retain_exact": 1 if retain_exact else 0,
            },
        }
