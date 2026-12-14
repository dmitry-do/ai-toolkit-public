#!/usr/bin/env python3
"""Compare a downloaded model folder with the Hugging Face repo, file by file.

    verify_download.py ORG/REPO LOCAL_DIR [--list-bad]

`hf download` has exited 0 while leaving shards as 0-byte files, so the size reported by the HF
tree API is the only check worth trusting. Prints one line per missing or wrong-size file and
exits 1 if there is any; with --list-bad prints only the bad paths (for re-downloading them).
If a local file has a `.orig` copy (fix_folded_norms.py keeps the original index that way), the
copy is compared instead. So a re-run of download.sh does not fetch the index again and undo
the fix. Python 3.9 standard library only.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hf_candidates import tree  # noqa: E402


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    list_bad = "--list-bad" in sys.argv
    if len(args) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    repo, local = args
    bad, total = [], 0
    for f in tree(repo):
        path, size = f["path"], f.get("size", 0)
        total += size
        p = os.path.join(local, path)
        if os.path.isfile(p + ".orig"):
            p += ".orig"
        have = os.path.getsize(p) if os.path.isfile(p) else None
        if have != size:
            bad.append(path)
            if not list_bad:
                print("BAD  %s  local=%s  hf=%d" % (path, "missing" if have is None else have, size))
    if list_bad:
        print("\n".join(bad))
    elif not bad:
        print("OK   %s: all files match (%.2f GiB)" % (repo, total / 1024 ** 3))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
