#!/usr/bin/env python3
"""Measure a model on this Mac: memory per token, prefill and decode speed, prompt-cache reuse.

    bench.py --home DIR --key KEY [--server-args "--kv-bits 8"] [--tokens 8000,65536]
             [--verify-tokens 16000] [--quick] [--cap-gib 30] [--json out.json] [--keep]

It runs the server itself (llm-server.sh), so stop pi sessions first; any running server is stopped.

Phase A, prompt cache OFF (APC_ENABLED=0), fresh server: one prompt per size (smallest first,
random prefix). After each, the server's phys_footprint_peak (`footprint`; RSS misses GPU memory).
The last two sizes give a line, peak = intercept + slope x tokens. Keep them far apart and the
large one near half the target context (default 8k and 64k): below ~16k, things that fill once
and then stop (MLX's buffer pool, Qwen's unquantized first 5000 KV tokens) make the slope read up to
2x too high. --quick uses 4k and 16k: fast, but only an upper bound. The cache is off here because
its RAM tier copies each prompt's KV (up to apc.mem_gb), which would also inflate the slope; the
projection adds apc.mem_gb back as a constant instead:
    projected peak(ctx) = intercept + slope x ctx + apc.mem_gb
Recommended context: the largest multiple of 8k (at most --max-context) with projected peak
<= cap - 4 GiB. Token-queue timeout: above that context's cold prefill time.

Phase B, prompt cache ON (as pi runs it), fresh server: one prompt (--verify-tokens, default 16k;
--quick 8k), its peak checked against the projection (refit if above), then turn 2 = that prompt +
the answer + a short question. Its
usage.prompt_tokens_details.cached_tokens should cover almost all of turn 1 (PASS >= 90%).

--confirm N skips phase A and runs phase B at N tokens: a direct measurement for a context above
the recommendation (long-range growth flattens, so the line overshoots a little; Qwen3.8-27B
8-bit KV on 36 GB: line says 96k, direct runs allow ~128k). N is confirmed if the measured peak
plus the full cache RAM stays at least 2 GiB under the cap, and a cached turn 2 at N tokens works.
The turn 2 matters when the weights fill most of the cap: mlx-vlm sizes the prompt-cache budget
from free RAM, and on 128 GB with 104 GiB of weights, turn 2 failed above ~90k (APCAdmissionError)
while the line said 120k. It costs one cold prefill of N tokens.

Splash and sushi size their own memory and cache, so for them phase A does not apply: without
--confirm, a model on one of them is confirmed at the context in llm.json.

After the sanity check, --confirm also shows the model a picture (vision models) and times a reply of
a few hundred tokens: a one-line answer is too short to measure the writing speed.

Before any measurement, a sanity check asks "What is 17 times 3?" at temperature 0. A build that
loads but writes noise (folded norms, a stale prompt cache) stops the run there, with exit code 4.

A watchdog samples the footprint every second and stops the server above the cap, so a test
that is too large does not push the Mac into swap. Python 3.9 standard library only.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import random
import signal
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import zlib

GIB = 1024 ** 3
HEADROOM = 4.0
STEP = 8192
WORDS = ("river stone lamp orbit cedar quartz harbor violet copper meadow signal falcon ember "
         "glacier lantern mosaic nickel prism saddle tundra velvet willow zephyr basalt canyon "
         "delta fjord garnet hazel iris juniper kelp lotus marble nectar onyx pepper quill "
         "raven sable thistle umber vapor walnut yarrow zinc amber birch cobalt dune").split()


def footprint(pid: int) -> tuple:
    # Splash's engine, which holds the model, is a child of the server process.
    kids = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()
    args = [x for p in [str(pid)] + kids for x in ("-p", p)]
    out = subprocess.run(["footprint"] + args + ["-f", "bytes"], capture_output=True, text=True).stdout
    cur = peak = 0
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("phys_footprint:"):
            cur += int(line.split()[1])
        elif line.startswith("phys_footprint_peak:"):
            peak += int(line.split()[1])
    return cur, peak


def gpu_cap_gib(conf: dict) -> float:
    mb = int(subprocess.run(["sysctl", "-n", "iogpu.wired_limit_mb"], capture_output=True, text=True).stdout.strip() or 0)
    if mb:
        return mb / 1024.0
    code = "import mlx.core as mx; print(mx.device_info()['max_recommended_working_set_size'])"
    out = subprocess.run([conf["venv_python"], "-c", code], capture_output=True, text=True).stdout.strip()
    return int(out) / GIB if out else 0.7 * int(subprocess.run(
        ["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) / GIB


def filler(n_words: int, rng: random.Random) -> str:
    lines, i = [], 0
    while n_words > 0:
        k = min(12, n_words)
        # Fixed-width numbers: with "%d", long prompts had longer numbers than the short calibration
        # prompt, and a "98304-token" prompt came out at 104906 tokens.
        lines.append("%05d. %s." % (i, " ".join(rng.choice(WORDS) for _ in range(k))))
        n_words -= k
        i += 1
    return "\n".join(lines)


def chat(port: int, body: dict, timeout: float) -> dict:
    """Streaming request; returns ttft, total time, usage, text."""
    body = dict(body, stream=True, stream_options={"include_usage": True})
    req = urllib.request.Request("http://127.0.0.1:%d/v1/chat/completions" % port,
                                 data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    t0 = time.time()
    ttft, usage, text, reasoning = None, None, [], []
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                ev = json.loads(data)
            except ValueError:
                continue
            if ev.get("error"):
                err = ev["error"]
                raise RuntimeError(err.get("message", str(err)) if isinstance(err, dict) else str(err))
            for ch in ev.get("choices") or []:
                d = ch.get("delta") or {}
                piece = d.get("content") or d.get("reasoning_content") or d.get("reasoning")
                if piece:
                    if ttft is None:
                        ttft = time.time() - t0
                    if d.get("content"):
                        text.append(d["content"])
                    else:
                        reasoning.append(piece)
            if ev.get("usage"):
                usage = ev["usage"]
    return {"ttft": ttft or (time.time() - t0), "total": time.time() - t0, "usage": usage or {},
            "text": "".join(text), "reasoning": "".join(reasoning)}


class Watchdog(threading.Thread):
    def __init__(self, pid: int, limit: float):
        super().__init__(daemon=True)
        self.pid, self.limit, self.max, self.tripped, self.stop = pid, limit, 0, False, False

    def run(self) -> None:
        while not self.stop:
            cur, _ = footprint(self.pid)
            self.max = max(self.max, cur)
            if cur > self.limit * GIB:
                self.tripped = True
                print("\nwatchdog: footprint %.1f GiB > %.1f GiB, stopping the server" % (cur / GIB, self.limit),
                      file=sys.stderr)
                os.kill(self.pid, signal.SIGTERM)
                return
            time.sleep(1)


def server(home: str, action: str, key: str = "", args=None, apc: bool = True) -> None:
    env = dict(os.environ, LLM_HOME=home, APC_ENABLED="1" if apc else "0")
    cmd = [os.path.join(home, "bin", "llm-server.sh"), action] + ([key] if key else []) + (args or [])
    if subprocess.run(cmd, env=env).returncode != 0:
        raise SystemExit("bench: llm-server.sh %s failed" % action)


def read_pid(home: str) -> int:
    return int(open(os.path.join(home, "run", "server.pid")).read().strip())


def prompt_of(n_tokens: int, wpt: float, rng: random.Random) -> list:
    text = ("Session %08x. Read the numbered notes below; you will be asked about them.\n%s\n\n"
            "Reply with one short sentence about note 3." % (rng.getrandbits(32), filler(int(n_tokens * wpt), rng)))
    return [{"role": "user", "content": text}]


def measure(port: int, pid: int, base: dict, msgs: list, dog: Watchdog) -> tuple:
    r = chat(port, dict(base, messages=msgs), 4 * 3600)
    _, peak = footprint(pid)
    pt = r["usage"].get("prompt_tokens", 0)
    ct = r["usage"].get("completion_tokens", 0)
    if not pt:
        raise RuntimeError("no prompt tokens processed: the server rejected the request (see logs/mlx-vlm.log)")
    dec = (ct - 1) / (r["total"] - r["ttft"]) if ct > 1 and r["total"] > r["ttft"] else None
    p = {"tokens": pt, "peak_gib": round(peak / GIB, 2), "prefill_tok_s": round(pt / r["ttft"], 1),
         "decode_tok_s": round(dec, 1) if dec else None, "ttft_s": round(r["ttft"], 1)}
    print("%d tokens, peak %.2f GiB, prefill %.0f tok/s (%.0f s), decode %s tok/s" % (
        pt, p["peak_gib"], p["prefill_tok_s"], r["ttft"], p["decode_tok_s"]))
    return p, r


def sanity(port: int, base: dict) -> bool:
    """A model that loads can still write noise. Catch it before minutes of benchmarks."""
    msgs = [{"role": "user", "content": "What is 17 times 3? Reply with the number only."}]
    try:
        r = chat(port, dict(base, max_tokens=2048, messages=msgs), 600)
    except Exception as e:
        print("sanity check: request failed: %s" % e)
        return False
    ok = "51" in r["text"] + r["reasoning"]
    print("sanity check: 17 x 3 -> %r: %s" % ((r["text"] or r["reasoning"]).strip()[:60], "PASS" if ok else "FAIL"))
    if not ok:
        print("  The model loads but does not answer. For qwen4_exp, run fix_folded_norms.py on the model\n"
              "  folder. After any fix to the weights, delete the model's folder in LLM_HOME/cache/apc.\n"
              "  Otherwise try the next build. See references/gotchas.md.")
    return ok


def picture() -> str:
    """A 256 x 128 PNG, left half red, right half blue, as a data URL."""
    row = b"\0" + b"\xe0\x10\x10" * 128 + b"\x10\x20\xe0" * 128
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 256, 128, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(row * 128)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(png).decode()


def vision(port: int, base: dict) -> bool:
    msgs = [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": picture()}},
        {"type": "text", "text": "Which colour is the left half and which is the right half? Reply as: left, right."}]}]
    try:
        words = chat(port, dict(base, max_tokens=2048, messages=msgs), 600)["text"].lower()
    except Exception as e:
        print("vision check: request failed: %s" % e)
        return False
    ok = -1 < words.find("red") < words.find("blue")
    print("vision check: red | blue -> %r: %s" % (words.strip()[:60], "PASS" if ok else "FAIL"))
    return ok


def writing_speed(port: int, base: dict):
    """Tokens per second over a few hundred tokens: median of three replies on different topics."""
    rates = []
    for topic in ("how a sailing ship tacks", "why bread rises", "how a mechanical clock keeps time"):
        r = chat(port, dict(base, max_tokens=400, messages=[
            {"role": "user", "content": "Explain in about 300 words %s." % topic}]), 600)
        n = r["usage"].get("completion_tokens", 0)
        if n > 100 and r["total"] > r["ttft"]:
            rates.append((n - 1) / (r["total"] - r["ttft"]))
    rate = round(sorted(rates)[len(rates) // 2], 1) if rates else None
    print("writing speed, short prompts: %s tok/s" % rate)
    return rate


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--home", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--server-args", default=None, help='e.g. "--kv-bits 8" (default: the model\'s server_args)')
    ap.add_argument("--tokens", help="phase A sizes, comma list, smallest first (default 8000,65536)")
    ap.add_argument("--verify-tokens", type=int, help="phase B prompt size (default 16000)")
    ap.add_argument("--quick", action="store_true", help="phase A at 4k,16k and phase B at 8k: rough upper bound")
    ap.add_argument("--cap-gib", type=float, help="GPU cap (default: iogpu.wired_limit_mb or MLX's recommendation)")
    ap.add_argument("--max-context", type=int, default=131072)
    ap.add_argument("--max-tokens", type=int, default=48, help="tokens to generate per request")
    ap.add_argument("--effort", default="none", help="reasoning_effort sent with each request")
    ap.add_argument("--confirm", type=int, help="skip phase A; measure one prompt of this many tokens")
    ap.add_argument("--keep", action="store_true", help="leave the server running at the end")
    ap.add_argument("--json")
    a = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)

    home = os.path.expanduser(a.home)
    conf = json.load(open(os.path.join(home, "llm.json")))
    m = conf["models"][a.key]
    port = conf.get("port", 8092)
    args = a.server_args.split() if a.server_args is not None else None
    cap = a.cap_gib or gpu_cap_gib(conf)
    own_memory = m.get("backend") in ("splash", "sushi")
    apc_gib = 0.0 if own_memory else float((conf.get("apc") or {}).get("mem_gb", 2)) * 1e9 / GIB
    if own_memory and not a.confirm:
        a.confirm = int(0.97 * m["context"])
        print("%s runs on %s, which sizes its own memory: confirming its context instead" % (a.key, m["backend"]))
    model_id = "/".join(m["path"].split("/")[-2:]) if m.get("backend") == "splash" else m["path"]
    if a.effort == "none":  # the template's own word for it, or the lowest level of a model that always thinks
        a.effort = m["thinking_levels"][0] if m.get("thinking_off") is False else m.get("off_word", "none")
    rng = random.Random()
    base = {"model": model_id, "max_tokens": a.max_tokens, "temperature": 0.0, "reasoning_effort": a.effort}
    res = {"key": a.key, "model": m["repo"], "server_args": args if args is not None else m.get("server_args"),
           "cap_gib": round(cap, 2), "apc_gib": round(apc_gib, 2), "points": []}

    if a.confirm:
        return confirm(a, home, conf, m, port, args, cap, apc_gib, base, rng, res)

    # ---- Phase A: prompt cache off, fresh server.
    server(home, "stop")
    server(home, "start", a.key, args, apc=False)
    pid = read_pid(home)
    idle, _ = footprint(pid)
    res["idle_gib"] = round(idle / GIB, 2)
    print("%s: idle %.2f GiB, GPU cap %.1f GiB, budget %.1f GiB (prompt cache counted as %.1f GiB)" % (
        a.key, idle / GIB, cap, cap - HEADROOM, apc_gib))
    if not sanity(port, base):
        server(home, "stop")
        res["sanity"] = False
        _dump(a, res)
        return 4
    cal_words = 1500
    r = chat(port, dict(base, max_tokens=1, messages=[{"role": "user", "content": "%08x\n%s" % (
        rng.getrandbits(32), filler(cal_words, rng))}]), 600)
    wpt = cal_words / max(1, r["usage"].get("prompt_tokens", cal_words))
    dog = Watchdog(pid, cap)
    dog.start()
    print("phase A (prompt cache off):")
    sizes = a.tokens or ("4000,16000" if a.quick else "8000,65536")
    for n in [int(x) for x in sizes.split(",")]:
        print("  %6d tokens: " % n, end="", flush=True)
        try:
            p, _ = measure(port, pid, base, prompt_of(n, wpt, rng), dog)
        except Exception as e:
            print("request failed: %s" % e)
            break
        if dog.tripped:
            break
        res["points"].append(p)
    dog.stop = True
    res["watchdog_tripped"] = dog.tripped
    server(home, "stop")
    if dog.tripped or len(res["points"]) < 2:
        print("phase A incomplete; no projection")
        _dump(a, res)
        return 3

    (x1, y1), (x2, y2) = [(p["tokens"], p["peak_gib"]) for p in res["points"][-2:]]
    slope = max((y2 - y1) / (x2 - x1), 1e-9)
    icpt = y2 - slope * x2
    budget = cap - HEADROOM
    def proj(c: float) -> float:
        return icpt + slope * c + apc_gib
    ctx = int((budget - icpt - apc_gib) / slope) // STEP * STEP
    ctx = max(0, min(ctx, a.max_context))
    rate = res["points"][-1]["prefill_tok_s"]
    res.update(kb_per_token=round(slope * GIB / 1024, 1), intercept_gib=round(icpt, 2),
               recommended_context=ctx, projected_peak_gib=round(proj(ctx), 2),
               projected_peak_128k_gib=round(proj(131072), 2),
               decode_tok_s_short=res["points"][0]["decode_tok_s"], prefill_tok_s=rate,
               cold_prefill_min_at_context=round(ctx / rate / 60, 1) if rate else None,
               token_queue_timeout=max(3600, int(1.5 * ctx / rate) // 600 * 600 + 600) if rate else 3600)
    print("  slope %.1f KB/token, intercept %.2f GiB -> context %dk (projected peak %.1f GiB; 128k: %.1f GiB)" % (
        res["kb_per_token"], icpt, ctx // 1024, res["projected_peak_gib"], res["projected_peak_128k_gib"]))
    print("  cold prefill of %dk at %.0f tok/s: ~%.0f min -> token_queue_timeout %d s" % (
        ctx // 1024, rate, res["cold_prefill_min_at_context"], res["token_queue_timeout"]))
    if res["idle_gib"] > 0.7 * cap:
        res["confirm_needed"] = True
        print("  the weights fill %.0f%% of the cap, so free RAM can limit cached turns before the cap does:\n"
              "  run --confirm %d before you use this context" % (100 * res["idle_gib"] / cap, ctx))

    # ---- Phase B: prompt cache on (as pi runs it), long prompt, then turn 2.
    v = a.verify_tokens or (8000 if a.quick else 16000)
    server(home, "start", a.key, args, apc=True)
    pid = read_pid(home)
    dog = Watchdog(pid, cap)
    dog.start()
    print("phase B (prompt cache on):\n  %6d tokens: " % v, end="", flush=True)
    msgs = prompt_of(v, wpt, rng)
    try:
        p, r1 = measure(port, pid, base, msgs, dog)
    except Exception as e:
        print("request failed: %s" % e)
        p = r1 = None
    if p and not dog.tripped:
        res["verify"] = dict(p, projected_gib=round(proj(p["tokens"]), 2))
        print("  measured %.2f GiB vs projected %.2f GiB (projection includes the full %.1f GiB cache)" % (
            p["peak_gib"], res["verify"]["projected_gib"], apc_gib))
        if p["peak_gib"] > proj(p["tokens"]):
            # Growth is a little steeper at long range than the short points show: refit the slope
            # through this point (treating the cache as full) and redo the context.
            slope = (p["peak_gib"] - apc_gib - icpt) / p["tokens"]
            ctx = max(0, min(int((budget - icpt - apc_gib) / slope) // STEP * STEP, a.max_context))
            res.update(kb_per_token=round(slope * GIB / 1024, 1), recommended_context=ctx,
                       projected_peak_gib=round(proj(ctx), 2), projected_peak_128k_gib=round(proj(131072), 2),
                       slope_source="refit through the phase B point")
            print("  refit: %.1f KB/token -> context %dk (projected peak %.1f GiB)" % (
                res["kb_per_token"], ctx // 1024, res["projected_peak_gib"]))
        msgs2 = msgs + [{"role": "assistant", "content": r1["text"] or "OK."},
                        {"role": "user", "content": "Thanks. Now give note 5's first word only."}]
        r2 = chat(port, dict(base, messages=msgs2), 4 * 3600)
        u = r2["usage"]
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        t1 = r1["usage"].get("prompt_tokens", 0)
        res["cache_check"] = {"turn1_prompt_tokens": t1, "turn2_prompt_tokens": u.get("prompt_tokens"),
                              "turn2_cached_tokens": cached, "turn2_ttft_s": round(r2["ttft"], 1),
                              "pass": cached >= 0.9 * t1}
        print("  cache check: turn 2 reused %d of %d turn-1 tokens, first token after %.1f s -> %s" % (
            cached, t1, r2["ttft"], "PASS" if res["cache_check"]["pass"] else "FAIL"))
    dog.stop = True
    res["watchdog_tripped"] = dog.tripped
    if not a.keep:
        server(home, "stop")
    _dump(a, res)
    return 0 if not dog.tripped and res.get("cache_check", {}).get("pass") else 1


def confirm(a, home, conf, m, port, args, cap, apc_gib, base, rng, res) -> int:
    server(home, "stop")
    server(home, "start", a.key, args, apc=True)
    pid = read_pid(home)
    if not sanity(port, base):
        server(home, "stop")
        res["sanity"] = False
        _dump(a, res)
        return 4
    if "image" in m["input"]:
        res["vision"] = vision(port, base)
    res["writing_tok_s"] = writing_speed(port, base)
    r = chat(port, dict(base, max_tokens=1, messages=[{"role": "user", "content": "%08x\n%s" % (
        rng.getrandbits(32), filler(1500, rng))}]), 600)
    wpt = 1500 / max(1, r["usage"].get("prompt_tokens", 1500))
    dog = Watchdog(pid, cap)
    dog.start()
    print("confirm %s at %d tokens (prompt cache on; GPU cap %.1f GiB):\n  " % (a.key, a.confirm, cap), end="")
    msgs = prompt_of(a.confirm, wpt, rng)
    try:
        p, r1 = measure(port, pid, base, msgs, dog)
    except Exception as e:
        print("request failed: %s" % e)
        p = r1 = None
    cache_ok = False
    if p and not dog.tripped:
        # Turn 2 = turn 1 + answer + question, as pi sends it. It restores the cached prefix, which
        # needs its own memory budget; at long context this is the request that fails first.
        msgs2 = msgs + [{"role": "assistant", "content": r1["text"] or "OK."},
                        {"role": "user", "content": "Thanks. Now give note 5's first word only."}]
        try:
            r2 = chat(port, dict(base, messages=msgs2), 4 * 3600)
            cached = (r2["usage"].get("prompt_tokens_details") or {}).get("cached_tokens", 0)
            cache_ok = cached >= 0.9 * p["tokens"]
            print("  cached turn 2: reused %d of %d tokens -> %s" % (cached, p["tokens"], "PASS" if cache_ok else "FAIL"))
        except Exception as e:
            print("  cached turn 2 failed: %s" % e)
        _, peak2 = footprint(pid)
        p["peak_gib"] = max(p["peak_gib"], round(peak2 / GIB, 2))
    dog.stop = True
    if not a.keep:
        server(home, "stop")
    fits = bool(p) and not dog.tripped and p["peak_gib"] + apc_gib <= cap - 2.0
    ok = fits and cache_ok
    res.update(confirm=dict(p or {}, apc_gib=round(apc_gib, 2), limit_gib=round(cap - 2.0, 2),
                            cache_ok=cache_ok, ok=ok), watchdog_tripped=dog.tripped)
    if p:
        print("  peak %.2f GiB + cache %.1f GiB = %.1f GiB vs limit %.1f GiB -> %s" % (
            p["peak_gib"], apc_gib, p["peak_gib"] + apc_gib, cap - 2.0,
            "CONFIRMED: context %dk is safe" % (a.confirm // 1024) if ok
            else ("TOO BIG" if not fits else "NOT CONFIRMED: the cached turn failed; try 8k-16k less")))
    else:
        print("  NOT CONFIRMED: the first request failed; try 8k-16k less")
    _dump(a, res)
    return 0 if ok else 1


def _dump(a, res: dict) -> None:
    if a.json:
        with open(a.json, "w") as f:
            json.dump(res, f, indent=2)


if __name__ == "__main__":
    sys.exit(main())
