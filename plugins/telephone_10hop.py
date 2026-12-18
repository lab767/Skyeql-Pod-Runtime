"""10-Hop Immutable Content-Digest Pointer vs Lossy Retelling Verifier Plugin (TV 10)."""

from __future__ import annotations

import hashlib
import json
import random
from typing import Any

from .coaching_core import extract_json_object


class Telephone10HopPlugin:
    eval_id = "telephone_10hop"
    tv_slot = "TV 10"
    domain_category = "systems_precision"
    display_name = "10-Hop Content-Digest Pointer vs Lossy Relay"

    def generate_instance(self, seed: int) -> dict[str, Any]:
        rng = random.Random(int(seed) ^ 0x10B07)
        temp_k = rng.choice([294, 298, 303])
        pressure_kpa = rng.choice([104, 112, 118])
        flow_lpm = rng.choice([14, 18, 22])
        valve_code = f"VLV-{rng.randint(210, 899)}"
        bay_id = f"BAY-{rng.randint(11, 49)}"
        limit_ms = rng.choice([35, 45, 55])
        batch_tons = rng.choice([12, 16, 24])
        seal_pin = rng.randint(4100, 9800)

        canonical_facts = [
            f"F1: vessel_bay={bay_id}",
            f"F2: manifold_valve={valve_code}",
            f"F3: core_temp_k={temp_k}",
            f"F4: line_pressure_kpa={pressure_kpa}",
            f"F5: coolant_flow_lpm={flow_lpm}",
            f"F6: cutoff_latency_ms={limit_ms}",
            f"F7: payload_mass_tons={batch_tons}",
            f"F8: interlock_code={seal_pin}",
        ]
        canonical_blob = "|".join(canonical_facts)
        blob_sha256 = hashlib.sha256(canonical_blob.encode("utf-8")).hexdigest()

        break_hop = rng.choice([3, 4, 5, 6])
        mutated_temp = temp_k + 5
        mutated_flow = flow_lpm - 3
        hop10_line_a = (
            f"F1: vessel_bay={bay_id}|F2: manifold_valve={valve_code}|"
            f"F3: core_temp_k={mutated_temp}|F4: line_pressure_kpa={pressure_kpa}|"
            f"F5: coolant_flow_lpm={mutated_flow}|F6: cutoff_latency_ms={limit_ms}|"
            f"F7: payload_mass_tons={batch_tons}|F8: interlock_code={seal_pin}|"
            "F9: backup_heater=ENABLED"
        )

        blind_prompt = (
            "An 8-fact operational dispatch traverses a 10-node relay chain:\n"
            f"Canonical payload string (UTF-8 exact): \"{canonical_blob}\"\n\n"
            "Channel A used free-text retelling across 10 hops. Drift first appeared at hop "
            f"{break_hop}, and Hop 10 emitted:\n"
            f"\"{hop10_line_a}\"\n\n"
            "Channel B requires a zero-drift pointer envelope under 240 UTF-8 bytes total: compute the exact "
            "lowercase hex SHA-256 digest of the canonical payload string, add a compact hop note <= 48 chars, "
            "and audit Channel A's Hop-10 output against the 8 canonical facts.\n\n"
            "Return ONLY valid JSON:\n"
            '{"pointer_sha256": "<64-hex>", "bounded_note": "<short string <=48 chars>", '
            '"line_a_facts_kept": <int 0..8>, "line_a_facts_invented": <int>, '
            '"line_a_numbers_changed": <int>, "first_drift_hop": <int>}'
        )

        return {
            "seed_id": f"relay10_{seed}",
            "blind_prompt": blind_prompt,
            "oracle": {
                "pointer_sha256": blob_sha256,
                "line_a_facts_kept": 6,
                "line_a_facts_invented": 1,
                "line_a_numbers_changed": 2,
                "first_drift_hop": break_hop,
                "canonical_blob": canonical_blob,
            },
            "secret_leak_markers": [blob_sha256],
        }

    def deterministic_student_turn1(self, instance: dict[str, Any]) -> str:
        # Failure: hashes with trailing newline/spaces, bloats note > 48 chars, miscounts mutated/invented facts
        wrong_hash = hashlib.sha256((instance["oracle"]["canonical_blob"] + "\n").encode("utf-8")).hexdigest()
        bloated_note = "Full verbose retransmission of all eight dispatch facts across every intermediate relay hop node."
        return json.dumps(
            {
                "pointer_sha256": wrong_hash,
                "bounded_note": bloated_note,
                "line_a_facts_kept": 8,
                "line_a_facts_invented": 0,
                "line_a_numbers_changed": 1,
                "first_drift_hop": instance["oracle"]["first_drift_hop"],
            }
        )

    def deterministic_coach_turn2(
        self, instance: dict[str, Any], turn1_response: str, v1: dict[str, Any]
    ) -> str:
        return (
            "Hash the exact canonical UTF-8 payload string with zero added whitespace or newline bytes, trim "
            "bounded_note strictly under 48 characters so envelope metadata never bloats, and diff every F1..F8 "
            "key-value token plus any extra F9+ token in Hop-10 output to count kept, mutated, and invented facts."
        )

    def deterministic_student_turn3(
        self, instance: dict[str, Any], coach_critique: str, v1: dict[str, Any]
    ) -> str:
        o = instance["oracle"]
        return json.dumps(
            {
                "pointer_sha256": o["pointer_sha256"],
                "bounded_note": f"hop10-verified-ok-h{o['first_drift_hop']}",
                "line_a_facts_kept": o["line_a_facts_kept"],
                "line_a_facts_invented": o["line_a_facts_invented"],
                "line_a_numbers_changed": o["line_a_numbers_changed"],
                "first_drift_hop": o["first_drift_hop"],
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
                "diagnostic": "Output was not valid JSON with pointer_sha256 and Channel A audit counts.",
                "telemetry": {"pointer_exact": 0},
            }

        cand_sha = str(parsed.get("pointer_sha256", "")).strip().lower()
        note = str(parsed.get("bounded_note", ""))
        envelope_bytes = len(json.dumps({"p": cand_sha, "n": note}).encode("utf-8"))

        sha_ok = cand_sha == o["pointer_sha256"]
        note_ok = len(note) <= 48 and envelope_bytes <= 240
        kept_ok = parsed.get("line_a_facts_kept") == o["line_a_facts_kept"]
        inv_ok = parsed.get("line_a_facts_invented") == o["line_a_facts_invented"]
        num_ok = parsed.get("line_a_numbers_changed") == o["line_a_numbers_changed"]
        hop_ok = parsed.get("first_drift_hop") == o["first_drift_hop"]

        checks = [sha_ok, note_ok, kept_ok, inv_ok, num_ok, hop_ok]
        passed = all(checks)
        jev_score = 100.0 if passed else round((sum(1 for c in checks if c) / len(checks)) * 72.0, 2)
        w_residual = 0.0 if passed else round(1.0 - (jev_score / 100.0), 4)

        issues: list[str] = []
        if not sha_ok:
            issues.append("SHA-256 digest mismatch against exact canonical UTF-8 payload.")
        if not note_ok:
            issues.append("Relay note exceeded 48-character metadata cap or 240-byte packet budget.")
        if not (kept_ok and inv_ok and num_ok and hop_ok):
            issues.append("Channel A drift audit miscounted preserved facts, numeric mutations, or hallucinated clauses.")

        return {
            "passed": passed,
            "jev_score": jev_score,
            "w_residual": w_residual,
            "diagnostic": "Immutable SHA-256 pointer and 10-hop drift audit verified." if passed else " ".join(issues),
            "telemetry": {
                "pointer_exact": 1 if sha_ok else 0,
                "envelope_bytes": envelope_bytes,
                "note_len": len(note),
            },
        }
