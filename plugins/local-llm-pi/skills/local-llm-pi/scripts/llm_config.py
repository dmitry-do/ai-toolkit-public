#!/usr/bin/env python3
"""Write and edit llm.json (the model registry the launcher reads) and pi's models.json.

    llm_config.py init --home DIR --models-dir DIR --pick pick.json [--port 8092] [--default KEY]
    llm_config.py set --home DIR models.qwen.context 98304      (value parsed as JSON when it can be)
    llm_config.py detect-thinking --home DIR KEY                (read effort levels from the chat template)
    llm_config.py add-splash --home DIR KEY [--path MODEL_DIR] [--context N] [--default]
                                                                (a model of assets/splash-models.json)
    llm_config.py add-sushi --home DIR KEY PACK_DIR [--context N] [--pi-name NAME] [--default]
                                                                (a sushi pack as one more model)
    llm_config.py pi-models --home DIR [--out ~/.pi/agent/models.json | --print]
    llm_config.py show --home DIR

llm.json is the one source of truth: the launcher builds its menu from it, llm-server.sh takes the
path, prefill step and server args from it, and `pi-models` turns it into pi's provider block.
A model with "backend": "sushi" or "splash" runs under `sushi serve` or `splash serve` instead of
mlx-vlm (see add-sushi, add-splash).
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


# sushi's built-in thinking-effort tables (docs/server-http-apis.md, sushi 1.9.3). GLM cannot turn
# thinking off, so pi's "off" goes to its lowest word there.
SUSHI_FAMILIES = {
    "deepseek_v41": {"pi_name": "deepseek-v4.1-flash", "thinking_levels": ["low", "medium", "high", "xhigh", "max"]},
    "qwen4_exp": {"pi_name": "qwen3.8-flash-next-sushi", "thinking_levels": ["low", "medium", "xhigh"]},
    "hy_v4_flash": {"pi_name": "hy4-flash", "thinking_levels": ["high", "max"]},
    "glm5_next": {"pi_name": "glm-5.3-flash", "thinking_levels": ["low", "high", "max"], "thinking_off": False},
}


def menu_text(m: dict) -> str:
    ctx = "%dk context" % (m["context"] // 1024)
    kv = ", 8-bit KV" if "--kv-bits" in m.get("server_args", []) else ""
    speed = m.get("speed", "")
    quant = m["quant"] + (" (%s)" % m["backend"] if m.get("backend") else "")
    return "%-20s %s, %s, %s%s%s" % (
        m["pi_name"], quant, "vision" if "image" in m["input"] else "text only", ctx, kv,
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
        for k in ("thinking_off", "off_word"):
            if k in fam:
                m[k] = fam[k]
        m["menu"] = menu_text(m)
        conf["models"][slot] = m
    if a.default:
        conf["default"] = a.default
    elif "default" not in conf and conf["models"]:
        conf["default"] = next((k for k in ("qwen4", "inkling") if k in conf["models"]), next(iter(conf["models"])))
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
        args = m.get("server_args") or []
        if parts[2] == "context" and "--max-context" in args:
            args[args.index("--max-context") + 1] = str(val)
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


def thinking_map(levels: list, off: bool = True, off_word: str = "none") -> dict:
    """pi level -> smallest template level at or above it (or the largest there is); off -> off_word,
    or the lowest level for a model that always thinks."""
    lv = sorted([x for x in levels if x in LEVELS], key=LEVELS.index)
    out = {"off": off_word if off or not lv else lv[0]}
    for p in PI_LEVELS:
        above = [x for x in lv if LEVELS.index(x) >= LEVELS.index(p)]
        out[p] = above[0] if above else (lv[-1] if lv else p)
    return out


def api_id(m: dict) -> str:
    return "/".join(m["path"].split("/")[-2:]) if m.get("backend") == "splash" else m["path"]


def provider_block(conf: dict) -> dict:
    models = []
    for key, m in conf["models"].items():
        entry = {
            # mlx-vlm loads whatever path the request's `model` names; sushi routes a path to its pack.
            # Splash answers only to the name it was started with: the last two parts of the path.
            "id": api_id(m),
            "name": m["pi_name"],
            "reasoning": True,
            "thinkingLevelMap": thinking_map(m["thinking_levels"], m.get("thinking_off", True), m.get("off_word", "none")),
            "input": m["input"],
            "contextWindow": m["context"],
            "maxTokens": m["max_tokens"],
            # mlx-vlm defaults top_k to 0, so any top_k the model card wants must be sent.
            "samplingParams": m.get("sampling") or {},
            "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0},
        }
        if m.get("sampling_off"):
            entry["samplingParamsByThinkingLevel"] = {"off": m["sampling_off"]}
        models.append(entry)
    return {
        "name": "Local models (%s)" % ", ".join(m["pi_name"] for m in conf["models"].values()),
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


def cmd_add_sushi(a) -> int:
    p = conf_path(a.home)
    conf = load(p)
    path = os.path.abspath(os.path.expanduser(a.pack_dir))
    cfg = load(os.path.join(path, "config.json"))
    if cfg is None:
        print("add-sushi: no config.json in %s (is the pull finished?)" % path, file=sys.stderr)
        return 1
    fam_name = cfg.get("model_type", "?")
    fam = SUSHI_FAMILIES.get(fam_name, {})
    levels = a.thinking_levels.split(",") if a.thinking_levels else fam.get("thinking_levels")
    if not levels:
        print("add-sushi: unknown family %s; pass --thinking-levels" % fam_name, file=sys.stderr)
        return 1
    name = os.path.basename(path)
    bpw = name.rsplit("-", 1)[-1] if name.lower().endswith("bpw") else ""
    has_vision = any("vision" in k for k in cfg) or "vision_config" in cfg
    m = {
        "backend": "sushi",
        "repo": "%s/%s" % (os.path.basename(os.path.dirname(path)), name),
        "path": path,
        "family": fam_name,
        "pi_name": a.pi_name or fam.get("pi_name") or name.lower(),
        "quant": ("STQ " + bpw) if bpw else "sushi pack",
        "input": ["text", "image"] if has_vision else ["text"],
        # Server args go to `sushi serve`. --ctx-size keeps sushi's window equal to pi's.
        "server_args": ["--ctx-size", str(a.context)],
        "max_tokens": a.max_tokens,
        "context": a.context,
        "context_source": "not measured: set it after a long cached turn passes",
        # Empty: sushi applies the pack's own defaults (launch flag > generation_config.json > built-in).
        "sampling": {},
        "sampling_off": None,
        "thinking_levels": levels,
    }
    if fam.get("thinking_off") is False:
        m["thinking_off"] = False
    m["menu"] = menu_text(m)
    conf["models"][a.key] = m
    conf.setdefault("sushi_bin", shutil.which("sushi") or "sushi")
    if a.default:
        conf["default"] = a.key
    save(p, conf)
    print("added %s (%s, %s, %d context) to %s" % (a.key, m["pi_name"], fam_name, a.context, p))
    return 0


def cmd_add_splash(a) -> int:
    from splash_models import downloaded
    p = conf_path(a.home)
    conf = load(p, {}) or {}
    cat = load(os.path.join(HERE, "..", "assets", "splash-models.json"))["models"]
    if a.key not in cat:
        print("add-splash: no model %r (have: %s)" % (a.key, ", ".join(cat)), file=sys.stderr)
        return 1
    c = cat[a.key]
    root = os.path.join(os.path.expanduser(a.home), "models")
    builds = {os.path.join(root, *b["repo"].split("/")): b for b in c["builds"]}
    path = os.path.abspath(os.path.expanduser(a.path)) if a.path else next(
        (d for d in builds if downloaded(d)), None)
    cfg = load(os.path.join(path, "config.json")) if path else None
    draft = os.path.join(root, *c["draft"].split("/"))
    if cfg is None or not os.path.exists(os.path.join(draft, "config.json")):
        print("add-splash: %s is not downloaded (splash_models.py download)" % (c["draft"] if cfg else a.key), file=sys.stderr)
        return 1
    if cfg.get("model_type") not in c["model_types"]:
        print("add-splash: %s is %s, not %s" % (path, cfg.get("model_type"), "/".join(c["model_types"])), file=sys.stderr)
        return 1
    old = (conf.get("models") or {}).get(a.key, {})
    m = {
        "backend": "splash",
        "repo": "/".join(path.split("/")[-2:]),
        "path": path,
        "draft_path": draft,
        "family": cfg["model_type"],
        "pi_name": c["pi_name"],
        "quant": a.quant or builds.get(path, {}).get("quant") or old.get("quant") or "MLX",
        "input": ["text", "image"],
        # --max-context keeps Splash's window equal to pi's, and leaves the rest to other requests.
        "server_args": ["--max-context", str(a.context)] + c["server_args"],
        "max_tokens": c.get("max_tokens", 32768),
        "context": a.context,
        "context_source": "not measured: run bench.py --confirm",
        # Empty: Splash applies the sampling the model's publisher recommends.
        "sampling": {},
        "sampling_off": c.get("sampling_off"),
        "thinking_levels": c["thinking_levels"],
    }
    if not c["thinking_off"]:
        m["thinking_off"] = False
    m["menu"] = menu_text(m)
    conf.setdefault("models", {})[a.key] = m
    for k, v in (("port", 8092), ("pi_provider", "mlx-local"), ("thinking", "low"), ("default", a.key),
                 ("pi_bin", shutil.which("pi") or "pi"), ("splash_bin", shutil.which("splash") or "splash")):
        conf.setdefault(k, v)
    if a.default:
        conf["default"] = a.key
    save(p, conf)
    print("added %s (%s, splash, %d context) to %s\nnow run pi-models, or pi will not know the name" % (
        a.key, m["pi_name"], a.context, p))
    return 0


def cmd_show(a) -> int:
    conf = load(conf_path(a.home))
    print("port %s, provider %s, default %s, thinking %s" % (
        conf.get("port"), conf.get("pi_provider"), conf.get("default"), conf.get("thinking")))
    for k, m in conf["models"].items():
        print("  %-8s %s\n           %s\n           %s, ctx %d (%s), step %s, args %s" % (
            k, m["menu"], m["path"], m.get("backend", "mlx-vlm"), m["context"], m.get("context_source", "?"),
            m.get("prefill_step", "-"), " ".join(m["server_args"]) or "-"))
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
    p = sub.add_parser("add-splash")
    p.add_argument("--home", required=True)
    p.add_argument("key")
    p.add_argument("--path", help="model folder (default: the first build of the catalog under HOME/models)")
    p.add_argument("--quant", help="text for the menu")
    p.add_argument("--context", type=int, default=131072)
    p.add_argument("--default", action="store_true")
    p = sub.add_parser("add-sushi")
    p.add_argument("--home", required=True)
    p.add_argument("key")
    p.add_argument("pack_dir")
    p.add_argument("--context", type=int, default=131072)
    p.add_argument("--max-tokens", type=int, default=32768)
    p.add_argument("--pi-name")
    p.add_argument("--thinking-levels", help="comma list, e.g. low,medium,high (default: from the family)")
    p.add_argument("--default", action="store_true")
    p = sub.add_parser("pi-models")
    p.add_argument("--home", required=True)
    p.add_argument("--out", default="~/.pi/agent/models.json")
    p.add_argument("--print", action="store_true")
    p = sub.add_parser("show")
    p.add_argument("--home", required=True)
    a = ap.parse_args()
    return {"init": cmd_init, "set": cmd_set, "detect-thinking": cmd_detect_thinking,
            "add-splash": cmd_add_splash, "add-sushi": cmd_add_sushi, "pi-models": cmd_pi_models, "show": cmd_show}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
