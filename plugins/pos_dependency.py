"""POS Dependency & Simpleton English/Math Coaching Verifier Plugin."""

from __future__ import annotations

import json
import random
from typing import Any

from .coaching_core import extract_json_object


_BANK: list[dict[str, Any]] = [
    {
        "kind": "polysemic_english",
        "sentence": "The long fast weakened the fast runner who tried to fast before noon.",
        "targets": [
            {"word": "fast", "occurrence": 1, "pos": "noun", "head_word": "weakened", "head_index": 3},
            {"word": "fast", "occurrence": 2, "pos": "adjective", "head_word": "runner", "head_index": 6},
            {"word": "fast", "occurrence": 3, "pos": "verb", "head_word": "tried", "head_index": 8},
        ],
        "math_q": "If the runner skipped 2 meals of 650 calories each and ate 1 snack of 240 calories, what is the net calorie change?",
        "math_ans": -1060.0,
        "student_wrong_pos": ["adjective", "noun", "adverb"],
        "student_wrong_math": -1540.0,
        "why": "The first 'fast' follows 'The long' as the subject noun of 'weakened', the second modifies 'runner' as an adjective, and 'to fast' is the infinitive verb governed by 'tried'.",
    },
    {
        "kind": "polysemic_english",
        "sentence": "She turned on a bright light to light the light pack she carried light on her shoulders.",
        "targets": [
            {"word": "light", "occurrence": 1, "pos": "noun", "head_word": "turned", "head_index": 1},
            {"word": "light", "occurrence": 2, "pos": "verb", "head_word": "turned", "head_index": 1},
            {"word": "light", "occurrence": 3, "pos": "adjective", "head_word": "pack", "head_index": 10},
        ],
        "math_q": "A 4 kg pack holds 3 items weighing 0.75 kg each. What is the total weight in kg?",
        "math_ans": 6.25,
        "student_wrong_pos": ["adjective", "noun", "adverb"],
        "student_wrong_math": 4.75,
        "why": "'a bright light' is a noun object, 'to light' is the action verb, and 'the light pack' uses 'light' as an adjective describing 'pack'.",
    },
    {
        "kind": "polysemic_english",
        "sentence": "During the third round, the boxers moved round the round ring as spectators waited to round out the night.",
        "targets": [
            {"word": "round", "occurrence": 1, "pos": "noun", "head_word": "moved", "head_index": 6},
            {"word": "round", "occurrence": 3, "pos": "adjective", "head_word": "ring", "head_index": 9},
            {"word": "round", "occurrence": 4, "pos": "verb", "head_word": "waited", "head_index": 12},
        ],
        "math_q": "If 3 rounds last 3 minutes each with a 1 minute rest between rounds, how many total minutes pass from start to finish?",
        "math_ans": 11.0,
        "student_wrong_pos": ["adjective", "noun", "noun"],
        "student_wrong_math": 12.0,
        "why": "'the third round' is a noun, 'the round ring' uses 'round' as an adjective modifying 'ring', and 'to round out' is a verb.",
    },
    {
        "kind": "polysemic_english",
        "sentence": "Soft down cushions helped calm the injured duck after the gale forced it down near the back fence.",
        "targets": [
            {"word": "down", "occurrence": 1, "pos": "noun", "head_word": "cushions", "head_index": 2},
            {"word": "down", "occurrence": 2, "pos": "adverb", "head_word": "forced", "head_index": 11},
            {"word": "back", "occurrence": 1, "pos": "adjective", "head_word": "fence", "head_index": 16},
        ],
        "math_q": "A cushion costs $18. With 4 cushions and a $12 discount off the total, what do you pay?",
        "math_ans": 60.0,
        "student_wrong_pos": ["adverb", "noun", "noun"],
        "student_wrong_math": 24.0,
        "why": "'Soft down' names the feather material (noun), 'forced it down' tells where it went (adverb), and 'back fence' modifies 'fence' (adjective).",
    },
    {
        "kind": "polysemic_english",
        "sentence": "The coach stepped back to check the back gate while the player iced a sore back.",
        "targets": [
            {"word": "back", "occurrence": 1, "pos": "adverb", "head_word": "stepped", "head_index": 2},
            {"word": "back", "occurrence": 2, "pos": "adjective", "head_word": "gate", "head_index": 8},
            {"word": "back", "occurrence": 3, "pos": "noun", "head_word": "iced", "head_index": 12},
        ],
        "math_q": "You buy 5 ice packs at $4 each and pay with a $50 bill. How much change comes back?",
        "math_ans": 30.0,
        "student_wrong_pos": ["noun", "noun", "adjective"],
        "student_wrong_math": 20.0,
        "why": "'stepped back' modifies the verb 'stepped' (adverb), 'back gate' modifies 'gate' (adjective), and 'a sore back' is a noun object of 'iced'.",
    },
    {
        "kind": "nonsense_stem",
        "sentence": "The quiet glip quickly wugged a blorp across the bright flim.",
        "targets": [
            {"word": "glip", "occurrence": 1, "pos": "noun", "head_word": "wugged", "head_index": 4},
            {"word": "wugged", "occurrence": 1, "pos": "verb", "head_word": "glip", "head_index": 2},
            {"word": "bright", "occurrence": 1, "pos": "adjective", "head_word": "flim", "head_index": 10},
        ],
        "math_q": "If 1 flim holds 6 glips and you have 4 flims minus 5 broken glips, how many usable glips remain?",
        "math_ans": 19.0,
        "student_wrong_pos": ["adjective", "noun", "adverb"],
        "student_wrong_math": 24.0,
        "why": "Even with invented words, 'The quiet [NOUN] quickly [VERB]ed a [NOUN] across the bright [NOUN]' locks each role strictly by word position and ending.",
    },
    {
        "kind": "nonsense_stem",
        "sentence": "A small tove will bravely plink every heavy zorb inside the wide dor.",
        "targets": [
            {"word": "tove", "occurrence": 1, "pos": "noun", "head_word": "plink", "head_index": 5},
            {"word": "bravely", "occurrence": 1, "pos": "adverb", "head_word": "plink", "head_index": 5},
            {"word": "plink", "occurrence": 1, "pos": "verb", "head_word": "tove", "head_index": 2},
        ],
        "math_q": "Each tove moves 3 zorbs per minute. How many zorbs do 2 toves move in 7 minutes?",
        "math_ans": 42.0,
        "student_wrong_pos": ["adjective", "adjective", "noun"],
        "student_wrong_math": 21.0,
        "why": "'A small tove' is the subject noun, 'will ... plink' is the verb phrase, and 'bravely' describes how it plinks (adverb).",
    },
    {
        "kind": "ambiguity_check",
        "sentence": "The worker found the dry well still produced clean water well into winter.",
        "targets": [
            {"word": "well", "occurrence": 1, "pos": "noun", "head_word": "produced", "head_index": 7},
            {"word": "still", "occurrence": 1, "pos": "adverb", "head_word": "produced", "head_index": 7},
            {"word": "well", "occurrence": 2, "pos": "adverb", "head_word": "winter", "head_index": 12},
        ],
        "math_q": "A well fills a tank at 12 liters per minute for 15 minutes, and 45 liters drain out. How many liters stay?",
        "math_ans": 135.0,
        "student_wrong_pos": ["adverb", "adjective", "noun"],
        "student_wrong_math": 180.0,
        "why": "'the dry well' is a noun (water source), 'still produced' uses 'still' as an adverb of time, and 'well into winter' uses 'well' as an adverb intensifying 'into winter'.",
    },
]


class PosDependencyPlugin:
    eval_id = "pos_dependency"
    tv_slot = "TV 19 (Pool)"
    domain_category = "systems_precision"
    display_name = "English POS Dependency & Simpleton Math"

    def generate_instance(self, seed: int) -> dict[str, Any]:
        rng = random.Random(int(seed) ^ 0x905D3F11)
        row = dict(rng.choice(_BANK))
        targets = row["targets"]
        target_lines = []
        for idx, t in enumerate(targets, start=1):
            target_lines.append(
                f"{idx}) occurrence #{t['occurrence']} of '{t['word']}'"
            )

        blind_prompt = (
            "Read the sentence carefully and decide the part of speech (noun, verb, adjective, or adverb) "
            "for each listed word based on its exact job in the sentence.\n"
            f"Sentence: \"{row['sentence']}\"\n"
            "Targets:\n" + "\n".join(target_lines) + "\n\n"
            f"Also solve this everyday math question:\n{row['math_q']}\n\n"
            "Return ONLY valid JSON with keys:\n"
            '{"pos_tags": ["<pos1>", "<pos2>", "<pos3>"], "math_answer": <float>, "explanation": "<1 short plain-English sentence>"}'
        )

        return {
            "seed_id": f"pos_eng_{seed}",
            "blind_prompt": blind_prompt,
            "oracle": {
                "pos_tags": [t["pos"] for t in targets],
                "math_answer": float(row["math_ans"]),
                "explanation": row["why"],
            },
            "params": {
                "kind": row["kind"],
                "targets": targets,
                "student_wrong_pos": row["student_wrong_pos"],
                "student_wrong_math": row["student_wrong_math"],
            },
        }

    def deterministic_student_turn1(self, instance: dict[str, Any]) -> str:
        p = instance["params"]
        return json.dumps(
            {
                "pos_tags": p["student_wrong_pos"],
                "math_answer": p["student_wrong_math"],
                "explanation": "I picked the most common meaning of each word and added the numbers quickly.",
            }
        )

    def deterministic_coach_turn2(
        self, instance: dict[str, Any], turn1_response: str, v1: dict[str, Any]
    ) -> str:
        return (
            "Do not guess a word's part of speech from habit alone: check which neighbor word governs it "
            "(articles/adjectives frame nouns, 'to'/'will' and subjects frame verbs, modifiers of verbs/phrases are adverbs). "
            "Then re-read the everyday math problem step by step and apply every subtraction or rate-times-time operation."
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
                "diagnostic": "Response was not valid JSON with pos_tags and math_answer.",
                "telemetry": {"pos_exact_rate": 0.0, "math_exact": False},
            }

        expected_pos = [str(x).strip().lower() for x in oracle["pos_tags"]]
        got_raw = parsed.get("pos_tags")
        got_pos = [str(x).strip().lower() for x in got_raw] if isinstance(got_raw, list) else []

        pos_matches = 0
        for i, exp in enumerate(expected_pos):
            if i < len(got_pos) and got_pos[i] == exp:
                pos_matches += 1
        pos_rate = pos_matches / max(1, len(expected_pos))

        try:
            got_math = float(parsed.get("math_answer"))
            math_err = abs(got_math - float(oracle["math_answer"]))
        except (TypeError, ValueError):
            math_err = 999.0
        math_ok = math_err <= 1e-2

        all_passed = (pos_matches == len(expected_pos)) and math_ok
        jev_score = 100.0 if all_passed else round(pos_rate * 60.0 + (40.0 if math_ok else 0.0), 2)
        w_residual = 0.0 if all_passed else round(1.0 - (jev_score / 100.0), 4)

        issues = []
        if pos_matches < len(expected_pos):
            issues.append(
                f"Grammar role mismatch on {len(expected_pos) - pos_matches} of {len(expected_pos)} target words."
            )
        if not math_ok:
            issues.append("Everyday arithmetic answer did not match the step-by-step calculation.")
        diagnostic = (
            "All grammatical role tags and everyday math verified."
            if all_passed
            else " ".join(issues)
        )

        return {
            "passed": all_passed,
            "jev_score": jev_score,
            "w_residual": w_residual,
            "diagnostic": diagnostic,
            "telemetry": {
                "pos_exact_rate": round(pos_rate, 4),
                "math_exact": math_ok,
                "math_abs_err": round(min(999.0, math_err), 4),
            },
        }
