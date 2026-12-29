#!/usr/bin/env python3
"""Pick one mlx-vlm build per slot (qwen4, qwen, muse, inkling) that fits this Mac, with starting settings.

    pick_models.py --hw hw.json [--cap-gib 30] [--ram-gib 64] [--refresh]
                   [--slots qwen4,muse] [--candidates ../assets/candidates.json] [--json pick.json]

Fit rule (from measurements on an M3 Pro 36 GB, see references/tuning.md):
    peak ~= weights + 0.5 GiB idle overhead + 1.9 GiB prefill transient + context x KB/token
            + 1.86 GiB prompt-cache RAM (APC_MEMORY_MAX_GB 2 GB)
    peak <= GPU cap - 4 GiB headroom
Only one model is loaded at a time, so each slot is checked against the whole cap.
Context is rounded down to a multiple of 8k and capped at the slot's target (128k).
Choice: the first candidate (list order = quality order) that reaches 3/4 of the target context
(96k of 128k), so a few k of context never costs a whole quant level; if none does, the first that
reaches the minimum (64k). 8-bit KV is used only where the family
has a measured 8-bit figure and 16-bit KV falls short of the target.
These are starting numbers; the skill measures the real peak on the Mac and sets the context.
Candidates marked `broken` in candidates.json are listed but never chosen. A choice marked
`folded_norms` needs fix_folded_norms.py after the download. If the weights fill more than 70% of
the cap, free RAM can limit cached turns before the cap does, and bench.py --confirm decides.

GPU cap: --cap-gib, else the proposed cap in hw.json (RAM minus a reserve, needs the LaunchDaemon),
unless --current-cap, which uses wired_limit_mb or MLX's recommended working set (or 70% of RAM).
--ram-gib simulates another Mac (cap = RAM - reserve). --refresh re-reads sizes from Hugging Face.
Python 3.9 standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

GIB = 1024 ** 3
IDLE = 0.5
TRANSIENT = 1.9
APC_RAM = 2e9 / 1024 ** 3
HEADROOM = 4.0
STEP = 8192
GOOD_ENOUGH = 0.75
APC_DISK_GIB = 20


def reserve_for(ram_gib: float) -> float:
    return 6.0 if ram_gib <= 96 else ram_gib / 16.0


def cap_from(hw: dict, a) -> tuple:
    if a.cap_gib:
        return a.cap_gib, "given"
    if a.ram_gib:
        return a.ram_gib - reserve_for(a.ram_gib), "simulated %g GB Mac, raised cap" % a.ram_gib
    ram = hw["ram_bytes"] / GIB
    if a.current_cap:
        if hw.get("wired_limit_mb"):
            return hw["wired_limit_mb"] / 1024.0, "current iogpu.wired_limit_mb"
        if hw.get("recommended_working_set_bytes"):
            return hw["recommended_working_set_bytes"] / GIB, "MLX recommended working set (macOS default)"
        return ram * 0.70, "estimated macOS default (70% of RAM)"
    return hw["proposed_cap_mb"] / 1024.0, "proposed cap (RAM minus reserve; needs the LaunchDaemon)"


def refresh_sizes(cands: list) -> None:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from hf_candidates import tree  # noqa: E402
    for c in cands:
        try:
            c["bytes"] = sum(f.get("size", 0) for f in tree(c["repo"]) if f["path"].endswith(".safetensors"))
        except Exception as e:
            c["refresh_error"] = str(e)


def evaluate(c: dict, fam: dict, cap: float, target: int) -> dict:
    w = c["bytes"] / GIB
    fixed = w + IDLE + TRANSIENT + APC_RAM
    budget = cap - HEADROOM
    out = {"weights_gib": round(w, 2), "kv_bits": 16, "context": 0, "est_peak_gib": None}
    options = [(16, fam["kb_per_token"].get("16"))]
    if fam["kb_per_token"].get("8"):
        options.append((8, fam["kb_per_token"]["8"]))
    best = None
    for bits, kb in options:
        if not kb:
            continue
        room = budget - fixed
        ctx = int(max(0.0, room) * GIB / (kb * 1024)) // STEP * STEP
        ctx = min(ctx, target)
        cand = (ctx, bits, kb)
        # Prefer 16-bit KV when it already reaches the target; otherwise take the larger context.
        if best is None or (best[0] < target and ctx > best[0]):
            best = cand
    if best:
        ctx, bits, kb = best
        out.update(kv_bits=bits, context=ctx, kb_per_token=kb,
                   est_peak_gib=round(fixed + ctx * kb * 1024 / GIB, 1))
    return out


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hw", help="detect_hw.sh output")
    ap.add_argument("--candidates", default=os.path.join(here, "..", "assets", "candidates.json"))
    ap.add_argument("--cap-gib", type=float)
    ap.add_argument("--ram-gib", type=float, help="simulate a Mac with this much RAM")
    ap.add_argument("--current-cap", action="store_true", help="use today's GPU cap, not the proposed one")
    ap.add_argument("--refresh", action="store_true", help="re-read sizes from the HF API")
    ap.add_argument("--json", help="write the pick here")
    ap.add_argument("--slots", help="only these slots, comma list (default: all)")
    a = ap.parse_args()

    hw = {}
    if a.hw:
        with open(a.hw) as f:
            hw = json.load(f)
    elif not (a.ram_gib or a.cap_gib):
        ap.error("give --hw, --ram-gib or --cap-gib")
    with open(a.candidates) as f:
        data = json.load(f)
    cap, cap_src = cap_from(hw, a)
    print("GPU cap %.1f GiB (%s); budget for a model's peak: %.1f GiB" % (cap, cap_src, cap - HEADROOM))

    result = {"cap_gib": round(cap, 2), "cap_source": cap_src, "slots": {}}
    total_bytes = 0
    want = a.slots.split(",") if a.slots else list(data["slots"])
    if set(want) - set(data["slots"]):
        ap.error("unknown slot; have: " + ", ".join(data["slots"]))
    for slot, s in data["slots"].items():
        if slot not in want:
            continue
        if a.refresh:
            refresh_sizes(s["candidates"])
        rows = []
        for c in s["candidates"]:
            fam = data["families"][c["family"]]
            ev = evaluate(c, fam, cap, s["target_context"])
            ok = not c.get("broken")
            rows.append(dict(c, **ev, display=fam["display"], fits=ok and ev["context"] >= s["min_context"],
                             reaches_target=ok and ev["context"] >= GOOD_ENOUGH * s["target_context"]))
        chosen = next((r for r in rows if r["reaches_target"]), None) or next((r for r in rows if r["fits"]), None)
        print("\n%s slot (min %dk, target %dk):" % (s["label"], s["min_context"] // 1024, s["target_context"] // 1024))
        for r in rows:
            mark = "->" if r is chosen else ("  " if r["fits"] else " x")
            ctx = "%4dk kv%-2d peak~%5.1f" % (r["context"] // 1024, r["kv_bits"], r["est_peak_gib"] or 0) if r["fits"] else (
                "broken: " + r["broken"][:50] if r.get("broken") else "does not fit")
            print(" %s %-58s %7.1f GiB  %-30s %s" % (mark, r["repo"], r["weights_gib"], r["quant"][:30], ctx))
        if chosen is None:
            near = max(rows, key=lambda r: r["context"])
            if near["context"] > 0:
                print("    nothing reaches %dk; closest: %s at %dk (peak ~%.1f GiB). Offer it only as a"
                      " short-context option, or with the 4 GiB headroom cut (riskier)."
                      % (s["min_context"] // 1024, near["repo"], near["context"] // 1024, near["est_peak_gib"]))
            else:
                print("    nothing fits this slot, even with 0 context")
        else:
            total_bytes += chosen["bytes"]
            if chosen.get("folded_norms"):
                print("    %s stores folded norms: run fix_folded_norms.py on it after the download" % chosen["repo"])
            if chosen["weights_gib"] > 0.7 * cap:
                print("    its weights fill %.0f%% of the cap: cached turns can fail below %dk (free RAM runs out);"
                      " bench.py --confirm decides" % (100 * chosen["weights_gib"] / cap, chosen["context"] // 1024))
        result["slots"][slot] = {"chosen": chosen, "options": [r for r in rows if r["fits"]]}

    n_models = sum(1 for v in result["slots"].values() if v["chosen"])
    need = total_bytes / GIB + APC_DISK_GIB * n_models
    free = hw.get("disk_free_bytes", 0) / GIB if hw else None
    result["disk_needed_gib"] = round(need, 1)
    if free is not None:
        result["disk_free_gib"] = round(free, 1)
        print("\nDisk: chosen weights %.1f GiB + %d x %d GiB prompt cache = %.1f GiB; free %.1f GiB%s" % (
            total_bytes / GIB, n_models, APC_DISK_GIB, need, free, "" if free >= need else "  ** NOT ENOUGH **"))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(result, f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
