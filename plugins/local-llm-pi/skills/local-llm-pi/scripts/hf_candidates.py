#!/usr/bin/env python3
"""List MLX builds of a model family on Hugging Face, with exact sizes.

Model builds change every week, so the skill asks Hugging Face at run time instead of trusting a
hard-coded list. For each repo this prints the total weight size (from the tree API, the same
numbers download.sh checks against), the model_type and the quantization from config.json.

    hf_candidates.py --search Qwen3.8-Flash-Next [--search ...] [--model-type qwen4_exp]
                     [--max-gib 60] [--limit 40] [--json out.json] [--repo org/name ...]

--repo checks named repos directly (no search). Repos whose names suggest fine-tunes or
uncensored variants are skipped unless --all is given, because the skill wants the base model.
Python 3.9 standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
import urllib.request

API = "https://huggingface.co/api"
GIB = 1024 ** 3
# Names that mark a fine-tune, a merge or a drafter, not a plain quant of the base model.
SKIP = re.compile(
    r"uncensor|abliterat|heretic|obliterat|nsfw|-rp|writing|drafter|lora|coder|distill|"
    r"brilliance|fusion|unbound|cyber|hermes|basalt|gguf|nvfp4|exlr8|-mtp-drafter",
    re.I,
)


def get(url: str, timeout: int = 30):
    req = urllib.request.Request(url, headers={"User-Agent": "local-llm-pi/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def tree(repo: str, path: str = "") -> list:
    """All files of a repo (recursive), each with its size in bytes."""
    url = "%s/models/%s/tree/main%s?recursive=true" % (
        API, repo, ("/" + urllib.parse.quote(path)) if path else "")
    out = []
    while url:
        req = urllib.request.Request(url, headers={"User-Agent": "local-llm-pi/0.1"})
        with urllib.request.urlopen(req, timeout=60) as r:
            out.extend(x for x in json.load(r) if x.get("type") == "file")
            link = r.headers.get("Link") or ""
        m = re.search(r'<([^>]+)>;\s*rel="next"', link)
        url = m.group(1) if m else None
    return out


def config(repo: str):
    try:
        return get("https://huggingface.co/%s/raw/main/config.json" % repo)
    except Exception:
        return None


def quant_summary(cfg) -> str:
    if not cfg:
        return "?"
    q = cfg.get("quantization") or cfg.get("quantization_config") or {}
    if not q:
        return "none (bf16/fp16)"
    bits = q.get("bits")
    gs = q.get("group_size")
    mode = q.get("mode") or q.get("quant_method") or "affine"
    per_layer = sum(1 for v in q.values() if isinstance(v, dict))
    s = "%s %s-bit g%s" % (mode, bits, gs)
    if per_layer:
        s += " (+%d per-layer overrides, mixed)" % per_layer
    return s


def inspect(repo: str) -> dict:
    files = tree(repo)
    weights = sum(f.get("size", 0) for f in files if f["path"].endswith(".safetensors"))
    total = sum(f.get("size", 0) for f in files)
    cfg = config(repo)
    mt = None
    if cfg:
        mt = cfg.get("model_type")
        tc = cfg.get("text_config") or {}
        mt_text = tc.get("model_type")
    else:
        mt_text = None
    return {
        "repo": repo,
        "weights_bytes": weights,
        "total_bytes": total,
        "weights_gib": round(weights / GIB, 2),
        "model_type": mt,
        "text_model_type": mt_text,
        "quant": quant_summary(cfg),
        "vision": bool(cfg and cfg.get("vision_config")),
        "has_chat_template": any(f["path"].endswith(("chat_template.jinja", "tokenizer_config.json"))
                                 for f in files),
    }


def search(term: str, limit: int) -> list:
    q = urllib.parse.urlencode({"search": term, "filter": "mlx", "limit": limit, "sort": "downloads"})
    return [(m["id"], m.get("downloads", 0)) for m in get("%s/models?%s" % (API, q))]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--search", action="append", default=[])
    ap.add_argument("--repo", action="append", default=[])
    ap.add_argument("--model-type", action="append", default=[],
                    help="keep only these model_type values (config.json)")
    ap.add_argument("--max-gib", type=float, default=0, help="skip repos with larger weights")
    ap.add_argument("--limit", type=int, default=40)
    ap.add_argument("--all", action="store_true", help="do not skip fine-tunes / uncensored builds")
    ap.add_argument("--json", help="write results here")
    a = ap.parse_args()

    repos = [(r, None) for r in a.repo]
    for term in a.search:
        repos += [(r, d) for r, d in search(term, a.limit) if a.all or not SKIP.search(r)]
    seen, rows = set(), []
    for repo, dl in repos:
        if repo in seen:
            continue
        seen.add(repo)
        try:
            info = inspect(repo)
        except Exception as e:  # network error, gated repo
            print("skip %s: %s" % (repo, e), file=sys.stderr)
            continue
        if a.model_type and info["model_type"] not in a.model_type:
            continue
        if a.max_gib and info["weights_gib"] > a.max_gib:
            continue
        info["downloads"] = dl
        rows.append(info)
    rows.sort(key=lambda r: r["weights_bytes"])
    for r in rows:
        print("%7.2f GiB  %-60s %-14s %s%s  dl=%s" % (
            r["weights_gib"], r["repo"], r["model_type"], r["quant"],
            "  vision" if r["vision"] else "", r["downloads"] if r["downloads"] is not None else "-"))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(rows, f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
