#!/usr/bin/env python3
"""Suggest and download the models that Splash can serve on this Mac.

    splash_models.py suggest --hw hw.json [--home DIR]       table: the best build of each model here.
                                                             Exit 3: this Mac cannot run Splash, use mlx-vlm
    splash_models.py suggest --ram-gib N                     the same for another Mac
    splash_models.py download --home DIR KEY [KEY ...] --hw hw.json
                                                             builds and drafts, side by side
The list is assets/splash-models.json. `download` runs download.sh, which checks every file's size.
Then add each model with `llm_config.py add-splash`. Python 3.9 standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOG = os.path.join(HERE, "..", "assets", "splash-models.json")


def ram_gb(a) -> float:
    if a.ram_gib:
        return a.ram_gib
    if not a.hw:
        sys.exit("splash_models: give --hw hw.json or --ram-gib N")
    with open(a.hw) as f:
        return json.load(f)["ram_bytes"] / 1024 ** 3


def cannot_run(cat: dict, a) -> str:
    """Why Splash cannot run on the Mac in hw.json, or "". With --ram-gib only, nothing is known."""
    if not a.hw:
        return ""
    with open(a.hw) as f:
        hw = json.load(f)
    need = cat["splash"]
    chip = re.search(r"\bM(\d+)", hw.get("chip") or "")
    if not chip or int(chip.group(1)) < int(need["min_chip"].lstrip("M")):
        return "it needs an %s or newer, this is %s" % (need["min_chip"], hw.get("chip") or "an unknown chip")
    num = lambda v: [int(x) for x in re.findall(r"\d+", v)]
    if num(hw.get("macos") or "0") < num(need["min_macos"]):
        return "it needs macOS %s, this is %s (a macOS update fixes it)" % (need["min_macos"], hw.get("macos"))
    return ""


def best(model: dict, ram: float):
    return next((b for b in model["builds"] if ram >= b["min_ram_gb"]), None)


def folder(home: str, repo: str) -> str:
    return os.path.join(os.path.expanduser(home), "models", *repo.split("/"))


def downloaded(path: str) -> bool:
    """config.json comes first, so look for every file the index names and for no part files."""
    cache = os.path.join(path, ".cache", "huggingface", "download")
    if any(f.endswith(".incomplete") for _, _, files in os.walk(cache) for f in files):
        return False
    index = os.path.join(path, "model.safetensors.index.json")
    if not os.path.exists(index):
        return os.path.exists(os.path.join(path, "model.safetensors"))
    with open(index) as f:
        return all(os.path.exists(os.path.join(path, x)) for x in set(json.load(f)["weight_map"].values()))


def suggest(cat: dict, a) -> int:
    ram, total = ram_gb(a), 0.0
    why = cannot_run(cat, a)
    if why:
        print("Splash cannot run here: %s.\nUse the mlx-vlm fallback: pick_models.py --hw %s" % (why, a.hw))
        return 3
    print("Splash %s needs macOS %s and an %s or newer. This Mac: %.0f GB RAM.\n" % (
        cat["splash"]["version"], cat["splash"]["min_macos"], cat["splash"]["min_chip"], ram))
    for key, m in cat["models"].items():
        b = best(m, ram)
        if not b:
            print("  x  %-8s %-32s needs %d GB RAM" % (key, m["display"], min(x["min_ram_gb"] for x in m["builds"])))
            continue
        here = a.home and downloaded(folder(a.home, b["repo"]))
        total += 0 if here else b["gib"]
        print("  -> %-8s %-32s %6.1f GiB  %s%s%s%s\n       %s; %s" % (
            key, m["display"], b["gib"], "DEFAULT, " if key == cat.get("default") else "", b["quant"], ", tested: " + b["tested"] if b.get("tested") else "",
            ", downloaded" if here else "", b["repo"], m["good_for"]))
        for note in (b.get("note"), m.get("license_note")):
            if note:
                print("       note: %s" % note)
    print("\nTo download: %.0f GiB plus about 1 to 5 GiB per draft model." % total)
    return 0


def download(cat: dict, a) -> int:
    ram, jobs = ram_gb(a), {}
    why = cannot_run(cat, a)
    if why:
        sys.exit("splash_models: Splash cannot run here: %s. Use the mlx-vlm fallback (pick_models.py)" % why)
    for key in a.keys:
        if key not in cat["models"]:
            sys.exit("splash_models: no model %r (have: %s)" % (key, ", ".join(cat["models"])))
        b = best(cat["models"][key], ram)
        if not b:
            sys.exit("splash_models: no build of %s fits %.0f GB" % (key, ram))
        for repo in (b["repo"], cat["models"][key]["draft"]):
            jobs[repo] = None
    logs = os.path.join(os.path.expanduser(a.home), "logs")
    os.makedirs(logs, exist_ok=True)
    for repo in jobs:
        with open(os.path.join(logs, "download-%s.log" % repo.split("/")[1]), "w") as log:
            jobs[repo] = subprocess.Popen([os.path.join(HERE, "download.sh"), repo, folder(a.home, repo)],
                                          stdout=log, stderr=subprocess.STDOUT)
    bad = [repo for repo, p in jobs.items() if p.wait() != 0]
    for repo in jobs:
        print("%s  %s" % ("FAIL" if repo in bad else "OK  ", repo))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["suggest", "download"])
    ap.add_argument("keys", nargs="*")
    ap.add_argument("--hw")
    ap.add_argument("--ram-gib", type=float)
    ap.add_argument("--home")
    a = ap.parse_args()
    with open(CATALOG) as f:
        cat = json.load(f)
    if a.cmd == "download" and not (a.home and a.keys):
        ap.error("download needs --home and at least one key")
    return suggest(cat, a) if a.cmd == "suggest" else download(cat, a)


if __name__ == "__main__":
    sys.exit(main())
