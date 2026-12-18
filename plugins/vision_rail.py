"""Memory Stride & Reallocation Dangling-Pointer Verifier Plugin (TV 08)."""

from __future__ import annotations

import json
from typing import Any

from .coaching_core import extract_json_object


class VisionRailPlugin:
    eval_id = "vision_rail"
    tv_slot = "TV 08"
    domain_category = "systems_precision"
    display_name = "Spatial Stride & Pointer Reallocation Integrity"

    def _cases(self, seed: int) -> dict[str, Any]:
        variant = abs(int(seed)) % 3
        width = 640 + (abs(int(seed)) % 5) * 16
        channels = 3
        stride = width * channels + 32  # 64-byte hardware DMA row alignment padding

        if variant == 0:
            code_lines = [
                "1: uint8_t compute_roi_luma(const uint8_t* frame_buf, int width, int height, int row_stride_bytes) {",
                f"2:     const int channels = {channels};",
                "3:     uint64_t acc = 0;",
                "4:     for (int y = 0; y < height; ++y) {",
                "5:         const uint8_t* row_ptr = frame_buf + y * width * channels;",
                "6:         for (int x = 0; x < width; ++x) {",
                "7:             acc += row_ptr[x * channels + 1];",
                "8:         }",
                "9:     }",
                "10:    return static_cast<uint8_t>(acc / (width * height));",
                "11: }",
            ]
            return {
                "variant": "stride_mismatch",
                "code": "\n".join(code_lines),
                "fault_line": 5,
                "bug_category": "row_stride_padding_ignored",
                "required_tokens": ["row_stride_bytes", "y"],
                "forbidden_tokens": ["y * width * channels"],
                "fixed_line": "const uint8_t* row_ptr = frame_buf + static_cast<size_t>(y) * row_stride_bytes;",
                "wrong_line": 7,
                "stride_info": f"DMA buffer has width={width}, channels={channels}, row_stride_bytes={stride}.",
            }

        if variant == 1:
            code_lines = [
                "1: int append_and_read_anchor(std::vector<PatchBox>& boxes, const PatchBox& next_box) {",
                "2:     if (boxes.empty()) return -1;",
                "3:     const PatchBox* anchor_ptr = &boxes[0];",
                "4:     for (int k = 0; k < 4; ++k) {",
                "5:         boxes.push_back(next_box);",
                "6:     }",
                "7:     return anchor_ptr->x_min + boxes.back().x_max;",
                "8: }",
            ]
            return {
                "variant": "dangling_pointer_realloc",
                "code": "\n".join(code_lines),
                "fault_line": 7,
                "bug_category": "vector_reallocation_dangling_pointer",
                "required_tokens": ["boxes[0].x_min"],
                "forbidden_tokens": ["anchor_ptr->x_min"],
                "fixed_line": "return boxes[0].x_min + boxes.back().x_max;",
                "wrong_line": 5,
                "stride_info": "boxes starts with size == capacity == 1 before entering append_and_read_anchor.",
            }

        code_lines = [
            "1: def crop_rgba_tile(buf: memoryview, width: int, stride_bytes: int, x0: int, y0: int, tw: int, th: int) -> bytes:",
            "2:     bpp = 4",
            "3:     out = bytearray(tw * th * bpp)",
            "4:     for row in range(th):",
            "5:         src_off = (y0 + row) * (width * bpp) + x0 * bpp",
            "6:         dst_off = row * tw * bpp",
            "7:         out[dst_off : dst_off + tw * bpp] = buf[src_off : src_off + tw * bpp]",
            "8:     return bytes(out)",
        ]
        return {
            "variant": "python_memoryview_stride",
            "code": "\n".join(code_lines),
            "fault_line": 5,
            "bug_category": "row_stride_padding_ignored",
            "required_tokens": ["stride_bytes", "y0 + row"],
            "forbidden_tokens": ["(width * bpp)"],
            "fixed_line": "src_off = (y0 + row) * stride_bytes + x0 * bpp",
            "wrong_line": 7,
            "stride_info": f"Hardware capture buffer has width={width}, bpp=4, stride_bytes={width * 4 + 64}.",
        }

    def generate_instance(self, seed: int) -> dict[str, Any]:
        spec = self._cases(seed)
        blind_prompt = (
            "Inspect the numbered systems memory routine below and identify the exact line where spatial "
            "addressing or pointer lifetime corrupts memory reads.\n\n"
            f"Context: {spec['stride_info']}\n\n"
            f"{spec['code']}\n\n"
            "Return ONLY valid JSON with keys:\n"
            '{"fault_line": <int>, "bug_category": "<row_stride_padding_ignored|vector_reallocation_dangling_pointer>", '
            '"patched_statement": "<replacement single statement>"}'
        )
        return {
            "seed_id": f"vrail_{seed}",
            "blind_prompt": blind_prompt,
            "oracle": spec,
            "secret_leak_markers": [spec["fixed_line"], f"line {spec['fault_line']}"],
        }

    def deterministic_student_turn1(self, instance: dict[str, Any]) -> str:
        oracle = instance["oracle"]
        return json.dumps(
            {
                "fault_line": oracle["wrong_line"],
                "bug_category": "bounds_off_by_one",
                "patched_statement": "y * width * channels",
            }
        )

    def deterministic_coach_turn2(
        self, instance: dict[str, Any], turn1_response: str, v1: dict[str, Any]
    ) -> str:
        variant = instance["oracle"]["variant"]
        if variant == "dangling_pointer_realloc":
            return (
                "Check container backing-store lifetime across growth operations: caching a raw element address "
                "prior to appending invalidates that address when capacity doubles. Pinpoint the dereference of "
                "the invalidated address or re-index after growth completes."
            )
        return (
            "Check physical row pitch versus logical pixel width: DMA-aligned image buffers pad each scanline "
            "beyond width * bytes_per_pixel. Locate the byte-offset calculation that multiplies row index by "
            "unpadded pixel width instead of the byte stride parameter."
        )

    def deterministic_student_turn3(
        self, instance: dict[str, Any], coach_critique: str, v1: dict[str, Any]
    ) -> str:
        oracle = instance["oracle"]
        return json.dumps(
            {
                "fault_line": oracle["fault_line"],
                "bug_category": oracle["bug_category"],
                "patched_statement": oracle["fixed_line"],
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
                "diagnostic": "Candidate output was not valid JSON with fault_line, bug_category, and patched_statement.",
                "telemetry": {"exact_line_hit": 0},
            }

        try:
            cand_line = int(parsed.get("fault_line", -1))
        except (TypeError, ValueError):
            cand_line = -1
        cand_cat = str(parsed.get("bug_category", "")).strip()
        cand_patch = str(parsed.get("patched_statement", "")).strip()

        line_ok = cand_line == int(oracle["fault_line"])
        cat_ok = cand_cat == oracle["bug_category"]
        patch_ok = all(tok in cand_patch for tok in oracle["required_tokens"]) and not any(
            bad in cand_patch for bad in oracle["forbidden_tokens"]
        )

        score = (40.0 if line_ok else 0.0) + (30.0 if cat_ok else 0.0) + (30.0 if patch_ok else 0.0)
        passed = bool(line_ok and cat_ok and patch_ok)
        w_residual = 0.0 if passed else round((100.0 - score) / 100.0, 4)

        notes: list[str] = []
        if not line_ok:
            notes.append("Identified line number does not match the exact memory offset/dereference fault site.")
        if not cat_ok:
            notes.append("Root-cause memory category classification mismatch.")
        if not patch_ok:
            notes.append("Replacement statement still uses unpadded width arithmetic or invalidated pointer alias.")

        return {
            "passed": passed,
            "jev_score": score,
            "w_residual": w_residual,
            "diagnostic": "Exact fault site and memory-safe patch verified." if passed else " ".join(notes),
            "telemetry": {
                "exact_line_hit": 1 if line_ok else 0,
                "category_hit": 1 if cat_ok else 0,
                "patch_safe": 1 if patch_ok else 0,
            },
        }
