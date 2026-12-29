#!/usr/bin/env python3
"""Find and fix Qwen3.8-Flash-Next (qwen4_exp) builds that store their norms with `1 + w` folded in.

    fix_folded_norms.py MODEL_DIR [--check] [--apc-dir DIR]
    fix_folded_norms.py MODEL_DIR --clone DEST       (a corrected copy for Splash)

Qwen4ExpRMSNorm computes y * (1 + w). mlx-vlm keeps `w` in its own key layout
(`language_model.*`) and adds the 1 itself. It subtracts 1 only for checkpoints in mlx-lm's layout
(`model.layers.*`). Some builds use mlx-vlm's key names but store `1 + w`
(TensorFold/Qwen3.8-Flash-Next-MLX-4bit, 2026-12). mlx-vlm then adds 1 a second time, and the
model writes noise, even at temperature 0. Compared with Qwen/Qwen3.8-Flash-Next (BF16), each of
these norms was exactly 1.0 higher in that build; `linear_attn.norm` is not folded:
    q_norm, k_norm, q_layernorm, k_layernorm, hc_norm, norm_key, norm_query, norm_conv

Detection: the mean of each q_norm, k_norm, q_layernorm and k_layernorm weight. In Qwen's weights
these means are about -0.05 to 0.35. Folded, they are about 0.95 to 1.35. The median decides
(threshold 0.6).

Fix: writes MODEL_DIR/zz-norm-fix.safetensors with each folded norm minus 1 (same dtype; float32
math, then round to nearest even, as MLX does) and points those keys in
model.safetensors.index.json at it. mlx-vlm loads the indexed shards in sorted order and a later
file wins, so the original shards stay untouched. The original index is kept as
model.safetensors.index.json.orig (verify_download.py compares that one with Hugging Face).
--apc-dir also deletes this model's prompt-cache folders there: KV computed with the broken
weights would otherwise come back on a cache hit and look like noise.

--clone DEST makes a second model folder for Splash, which reads every .safetensors file, not only
the indexed ones, and refuses the fix file as "duplicate source tensor". DEST gets APFS clones of the
shards (no extra disk until a block changes) with the norms patched in place, and the original index.
MODEL_DIR stays as it is, fixed for mlx-vlm or not.

--check only reports. Exit codes: 0 not folded or fixed now, 3 folded (with --check),
4 already fixed, 2 usage or nothing to check. Python 3.9 standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import struct
import subprocess
import sys
from array import array

FOLDED = (".q_layernorm.weight", ".k_layernorm.weight", ".q_norm.weight", ".k_norm.weight",
          ".hc_norm.weight", ".norm_key.weight", ".norm_query.weight", ".norm_conv.weight")
PROBE = (".q_norm.weight", ".k_norm.weight", ".q_layernorm.weight", ".k_layernorm.weight")
FIX = "zz-norm-fix.safetensors"
INDEX = "model.safetensors.index.json"
THRESHOLD = 0.6


class Shard:
    def __init__(self, path: str):
        self.path = path
        with open(path, "rb") as f:
            n = struct.unpack("<Q", f.read(8))[0]
            self.header = json.loads(f.read(n))
        self.base = 8 + n

    def read(self, key: str) -> tuple:
        meta = self.header[key]
        a, b = meta["data_offsets"]
        with open(self.path, "rb") as f:
            f.seek(self.base + a)
            raw = f.read(b - a)
        return meta["dtype"], meta["shape"], raw


def decode(dtype: str, raw: bytes) -> list:
    if dtype == "BF16":
        words = array("I", (x << 16 for x in array("H", raw)))
        return list(struct.unpack("<%df" % len(words), words.tobytes()))
    if dtype == "F16":
        return list(struct.unpack("<%de" % (len(raw) // 2), raw))
    if dtype == "F32":
        return list(struct.unpack("<%df" % (len(raw) // 4), raw))
    raise ValueError("dtype %s not handled" % dtype)


def encode_minus_one(dtype: str, values: list) -> bytes:
    # float32 subtraction (round to nearest even), then the storage dtype, the way MLX casts.
    f32 = struct.pack("<%df" % len(values), *(v - 1.0 for v in values))
    if dtype == "F32":
        return f32
    if dtype == "F16":
        return struct.pack("<%de" % len(values), *struct.unpack("<%df" % len(values), f32))
    out = array("H")
    for b in array("I", f32):
        out.append(((b + 0x7FFF + ((b >> 16) & 1)) >> 16) & 0xFFFF)
    return out.tobytes()


def write_safetensors(path: str, tensors: dict) -> None:
    header, blobs, off = {"__metadata__": {"format": "mlx"}}, [], 0
    for key in sorted(tensors):
        dtype, shape, raw = tensors[key]
        header[key] = {"dtype": dtype, "shape": shape, "data_offsets": [off, off + len(raw)]}
        blobs.append(raw)
        off += len(raw)
    h = json.dumps(header, separators=(",", ":")).encode()
    h += b" " * (-len(h) % 8)
    with open(path + ".tmp", "wb") as f:
        f.write(struct.pack("<Q", len(h)))
        f.write(h)
        for blob in blobs:
            f.write(blob)
    os.replace(path + ".tmp", path)


def clone(d: str, dest: str) -> int:
    if os.path.exists(dest):
        print("fix_folded_norms: %s exists already" % dest, file=sys.stderr)
        return 2
    index = os.path.join(d, INDEX)
    source = index + ".orig" if os.path.exists(index + ".orig") else index
    weight_map = json.load(open(source))["weight_map"]
    tmp = dest + ".partial"
    os.makedirs(tmp)
    for name in sorted(os.listdir(d)):
        if name in (FIX, INDEX, INDEX + ".orig") or not os.path.isfile(os.path.join(d, name)):
            continue
        subprocess.run(["cp", "-c", os.path.join(d, name), os.path.join(tmp, name)], check=True)
    shutil.copyfile(source, os.path.join(tmp, INDEX))
    keys = sorted(k for k in weight_map if k.startswith("language_model.") and k.endswith(FOLDED))
    shards = {f: Shard(os.path.join(tmp, f)) for f in {weight_map[k] for k in keys}}
    means = []
    for k in keys:
        if k.endswith(PROBE):
            dtype, _, raw = shards[weight_map[k]].read(k)
            vals = decode(dtype, raw)
            means.append(sum(vals) / len(vals))
    if not means or statistics.median(means) <= THRESHOLD:
        shutil.rmtree(tmp)
        print("OK  the norms are not folded: Splash can serve %s itself" % d)
        return 0
    for k in keys:
        shard = shards[weight_map[k]]
        dtype, _, raw = shard.read(k)
        with open(shard.path, "r+b") as f:
            f.seek(shard.base + shard.header[k]["data_offsets"][0])
            f.write(encode_minus_one(dtype, decode(dtype, raw)))
    os.replace(tmp, dest)
    print("CLONED  %s, %d norm tensors corrected in place" % (dest, len(keys)))
    return 0


def clear_apc(apc_dir: str, model_dir: str) -> list:
    prefix = os.path.abspath(model_dir).lstrip("/").replace("/", "_") + "_"
    gone = []
    if os.path.isdir(apc_dir):
        for name in os.listdir(apc_dir):
            if name.startswith(prefix):
                shutil.rmtree(os.path.join(apc_dir, name), ignore_errors=True)
                gone.append(name)
    return gone


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model_dir")
    ap.add_argument("--check", action="store_true", help="only report")
    ap.add_argument("--apc-dir", help="also delete this model's prompt-cache folders here")
    ap.add_argument("--clone", metavar="DEST", help="write a corrected copy for Splash (APFS clone)")
    a = ap.parse_args()
    if a.clone:
        return clone(os.path.abspath(os.path.expanduser(a.model_dir)), os.path.abspath(os.path.expanduser(a.clone)))

    d = os.path.abspath(os.path.expanduser(a.model_dir))
    index_path = os.path.join(d, INDEX)
    if os.path.exists(os.path.join(d, FIX)) or os.path.exists(index_path + ".orig"):
        print("ALREADY FIXED  %s has %s" % (d, FIX))
        return 4
    try:
        config = json.load(open(os.path.join(d, "config.json")))
        weight_map = json.load(open(index_path))["weight_map"]
    except (OSError, ValueError, KeyError) as e:
        print("fix_folded_norms: cannot read config.json or %s in %s: %s" % (INDEX, d, e), file=sys.stderr)
        return 2
    if config.get("model_type") != "qwen4_exp":
        print("OK  model_type %s: this check is only for qwen4_exp" % config.get("model_type"))
        return 0
    keys = sorted(k for k in weight_map if k.startswith("language_model.") and k.endswith(FOLDED))
    if not keys:
        print("OK  no language_model.* norm keys (mlx-lm layout: mlx-vlm unfolds those itself)")
        return 0

    shards = {}
    def tensor(key):
        f = weight_map[key]
        if f not in shards:
            shards[f] = Shard(os.path.join(d, f))
        return shards[f].read(key)

    means = []
    for k in keys:
        if k.endswith(PROBE):
            dtype, _, raw = tensor(k)
            vals = decode(dtype, raw)
            means.append(sum(vals) / len(vals))
    med = statistics.median(means)
    folded = med > THRESHOLD
    print("%s  median mean of %d q/k norm weights: %+.3f (Qwen's own weights: about -0.05 to 0.35)" % (
        "FOLDED" if folded else "OK", len(means), med))
    if not folded:
        return 0
    if a.check:
        print("  run without --check to fix (writes %s, keeps the shards)" % FIX)
        return 3

    fixed = {}
    for k in keys:
        dtype, shape, raw = tensor(k)
        fixed[k] = (dtype, shape, encode_minus_one(dtype, decode(dtype, raw)))
    write_safetensors(os.path.join(d, FIX), fixed)
    shutil.copy2(index_path, index_path + ".orig")
    data = json.load(open(index_path))
    for k in keys:
        data["weight_map"][k] = FIX
    with open(index_path + ".tmp", "w") as f:
        json.dump(data, f, indent=2)
    os.replace(index_path + ".tmp", index_path)
    print("FIXED  %d norm tensors -> %s; index updated, original kept as %s.orig" % (len(fixed), FIX, INDEX))
    if a.apc_dir:
        gone = clear_apc(os.path.expanduser(a.apc_dir), d)
        print("  deleted %d prompt-cache folder(s) of this model in %s" % (len(gone), a.apc_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
