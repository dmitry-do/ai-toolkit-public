#!/usr/bin/env python3
"""Write and edit llm.json (the model registry the launcher reads) and pi's models.json.

    llm_config.py init --home DIR --models-dir DIR --pick pick.json [--port 8092] [--default KEY]
    llm_config.py set --home DIR models.qwen.context 98304      (value parsed as JSON when it can be)
    llm_config.py detect-thinking --home DIR KEY                (read effort levels from the chat template)
    llm_config.py pi-models --home DIR [--out ~/.pi/agent/models.json | --print]
    llm_config.py show --home DIR

llm.json is the one source of truth: the launcher builds its menu from it, llm-server.sh takes the
path, prefill step and server args from it, and `pi-models` turns it into pi's provider block.
`pi-models` replaces only this provider in models.json, keeps every other provider, and backs the
old file up first. Python 3.9 standard library only.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LEVELS = ["none", "minimal", "low", "medium", "high", "xhigh", "max"]
PI_LEVELS = ["minimal", "low", "medium", "high", "xhigh"]


def load(path: str, default=None):
    if not os.path.exists(path):
        return default
    with open(path) as f:
        return json.load(f)


def save(path: str, data) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def conf_path(home: str) -> str:
    return os.path.join(os.path.expanduser(home), "llm.json")


def menu_text(m: dict) -> str:
    ctx = "%dk context" % (m["context"] // 1024)
    kv = ", 8-bit KV" if "--kv-bits" in m.get("server_args", []) else ""
    speed = m.get("speed", "")
    return "%-20s %s, %s, %s%s%s" % (
        m["pi_name"], m["quant"], "vision" if "image" in m["input"] else "text only", ctx, kv,
        ("; " + speed) if speed else "")


def cmd_init(a) -> int:
    home = os.path.expanduser(a.home)
    cands = load(a.candidates)
    pick = load(a.pick)
    conf = load(conf_path(home), {}) or {}
    conf.setdefault("port", a.port)
    conf.setdefault("pi_provider", "mlx-local")
    conf.setdefault("thinking", "minimal")
    conf.setdefault("mlx_cache_gb", 2)
    conf.setdefault("token_queue_timeout", 3600)
    conf.setdefault("apc", {"mem_gb": 2, "disk_gb": 20})
    # mlx-vlm's own default reserve is 1/10 of the GPU working set. That is 3 GiB on 36 GB (the
    # tested setup), but 12 GiB on 128 GB, where it blocked every cached turn of a 104 GiB model.
    conf["apc"].setdefault("reserve_gb", round(min(4.0, float(pick.get("cap_gib") or 40) / 10), 1))
    conf["venv_python"] = os.path.join(home, ".venv-vlm", "bin", "python")
    conf["pi_bin"] = shutil.which("pi") or "pi"
    conf.setdefault("models", {})
    for slot, s in pick["slots"].items():
        c = s.get("chosen")
        if not c:
            continue
        fam = cands["families"][c["family"]]
        org, name = c["repo"].split("/", 1)
        m = {
            "repo": c["repo"],
            "path": os.path.join(os.path.expanduser(a.models_dir), org, name),
            "family": c["family"],
            "pi_name": fam["pi_name"],
            "quant": c["quant"],
            "input": ["text", "image"] if c.get("vision") else ["text"],
            "prefill_step": fam["prefill_step"],
            "server_args": ["--kv-bits", "8"] if c.get("kv_bits") == 8 else [],
            "max_tokens": fam["max_tokens"],
            "context": c["context"],
            "context_source": "estimate (pick_models.py); replace with a measured value",
            "sampling": fam["sampling"],
            "sampling_off": fam.get("sampling_off"),
            "thinking_levels": fam["thinking_levels"],
        }
        m["menu"] = menu_text(m)
        conf["models"][slot] = m
    if a.default:
        conf["default"] = a.default
    elif "default" not in conf and conf["models"]:
        conf["default"] = "inkling" if "inkling" in conf["models"] else next(iter(conf["models"]))
    os.makedirs(home, exist_ok=True)
    save(conf_path(home), conf)
    print("wrote %s (%s)" % (conf_path(home), ", ".join(conf["models"])))
    return 0


def cmd_set(a) -> int:
    p = conf_path(a.home)
    conf = load(p)
    try:
        val = json.loads(a.value)
    except ValueError:
        val = a.value
    node = conf
    parts = a.dotted.split(".")
    for k in parts[:-1]:
        node = node.setdefault(k, {})
    node[parts[-1]] = val
    if parts[0] == "models" and len(parts) >= 3 and parts[2] != "menu":
        m = conf["models"][parts[1]]
        m["menu"] = menu_text(m)
    save(p, conf)
    print("%s = %s" % (a.dotted, json.dumps(val)))
    return 0


def cmd_detect_thinking(a) -> int:
    conf = load(conf_path(a.home))
    m = conf["models"][a.key]
    code = ("import json,sys; from pathlib import Path; "
            "from mlx_vlm.server.model_discovery import model_reasoning_efforts as f; "
            "print(json.dumps(f(Path(sys.argv[1]))))")
    out = subprocess.run([conf["venv_python"], "-c", code, m["path"]], capture_output=True, text=True)
    if out.returncode != 0:
        print(out.stderr.strip(), file=sys.stderr)
        return 1
    levels = json.loads(out.stdout.strip() or "null")
    if not levels:
        print("%s: the template declares no effort list; keeping %s (check the template by hand)"
              % (a.key, m["thinking_levels"]))
        return 0
    m["thinking_levels"] = sorted(levels, key=lambda x: LEVELS.index(x) if x in LEVELS else 99)
    save(conf_path(a.home), conf)
    print("%s: thinking_levels = %s" % (a.key, m["thinking_levels"]))
    return 0


def thinking_map(levels: list) -> dict:
    """pi level -> smallest template level at or above it (or the largest there is); off -> none."""
    lv = sorted([x for x in levels if x in LEVELS], key=LEVELS.index)
    out = {"off": "none"}
    for p in PI_LEVELS:
        above = [x for x in lv if LEVELS.index(x) >= LEVELS.index(p)]
        out[p] = above[0] if above else (lv[-1] if lv else p)
    return out


def provider_block(conf: dict) -> dict:
    models = []
    for key, m in conf["models"].items():
        entry = {
            "id": m["path"],  # mlx-vlm loads whatever path the request's `model` names
            "name": m["pi_name"],
            "reasoning": True,
            "thinkingLevelMap": thinking_map(m["thinking_levels"]),
            "input": m["input"],
            "contextWindow": m["context"],
            "maxTokens": m["max_tokens"],
            # mlx-vlm defaults top_k to 0, so any top_k the model card wants must be sent.
            "samplingParams": m["sampling"],
            "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
        }
        if m.get("sampling_off"):
            entry["samplingParamsByThinkingLevel"] = {"off": m["sampling_off"]}
        models.append(entry)
    return {
        "name": "Local mlx-vlm (%s)" % ", ".join(m["pi_name"] for m in conf["models"].values()),
        "baseUrl": "http://127.0.0.1:%d/v1" % conf.get("port", 8092),
        "api": "openai-completions",
        "apiKey": "local",
        "compat": {
            "supportsStore": False,
            "supportsDeveloperRole": False,
            "supportsReasoningEffort": True,
            "thinkingFormat": "openai",
            "maxTokensField": "max_tokens",
            "supportsUsageInStreaming": True,
        },
        "models": models,
    }


def cmd_pi_models(a) -> int:
    conf = load(conf_path(a.home))
    block = provider_block(conf)
    name = conf.get("pi_provider", "mlx-local")
    if a.print:
        print(json.dumps({name: block}, indent=2))
        return 0
    out = os.path.expanduser(a.out)
    data = load(out, None)
    if data is not None:
        bak = "%s.bak-%s" % (out, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
        shutil.copy2(out, bak)
        print("backed up %s -> %s" % (out, bak))
    else:
        data = {"$schema": "https://pi.dev/schemas/models.schema.json", "providers": {}}
    data.setdefault("providers", {})[name] = block
    os.makedirs(os.path.dirname(out), exist_ok=True)
    save(out, data)
    print("wrote provider %s (%s) to %s" % (name, ", ".join(m["name"] for m in block["models"]), out))
    return 0


def cmd_show(a) -> int:
    conf = load(conf_path(a.home))
    print("port %s, provider %s, default %s, thinking %s" % (
        conf.get("port"), conf.get("pi_provider"), conf.get("default"), conf.get("thinking")))
    for k, m in conf["models"].items():
        print("  %-8s %s\n           %s\n           ctx %d (%s), step %s, args %s" % (
            k, m["menu"], m["path"], m["context"], m.get("context_source", "?"),
            m["prefill_step"], " ".join(m["server_args"]) or "-"))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--home", required=True)
    p.add_argument("--models-dir", required=True)
    p.add_argument("--pick", required=True)
    p.add_argument("--candidates", default=os.path.join(HERE, "..", "assets", "candidates.json"))
    p.add_argument("--port", type=int, default=8092)
    p.add_argument("--default")
    p = sub.add_parser("set")
    p.add_argument("--home", required=True)
    p.add_argument("dotted")
    p.add_argument("value")
    p = sub.add_parser("detect-thinking")
    p.add_argument("--home", required=True)
    p.add_argument("key")
    p = sub.add_parser("pi-models")
    p.add_argument("--home", required=True)
    p.add_argument("--out", default="~/.pi/agent/models.json")
    p.add_argument("--print", action="store_true")
    p = sub.add_parser("show")
    p.add_argument("--home", required=True)
    a = ap.parse_args()
    return {"init": cmd_init, "set": cmd_set, "detect-thinking": cmd_detect_thinking,
            "pi-models": cmd_pi_models, "show": cmd_show}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
