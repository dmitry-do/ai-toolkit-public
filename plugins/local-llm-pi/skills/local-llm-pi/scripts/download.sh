#!/bin/zsh
# Download a Hugging Face model repo and prove every file arrived whole.
#   download.sh ORG/REPO DEST_DIR
# Runs `hf download`, then checks each file's size against the HF API (verify_download.py).
# Files that are missing or the wrong size (hf has left 0-byte shards while exiting 0) are
# fetched again, passed as positional names: `--include a b` would treat b as a filename and
# drop the filter. Gives up after 3 repair rounds. Safe to re-run: finished files are skipped.
emulate -L zsh
set -o pipefail
HERE="${0:A:h}"
REPO="$1"; DEST="$2"
[[ -n "$REPO" && -n "$DEST" ]] || { echo "usage: download.sh ORG/REPO DEST_DIR" >&2; exit 2 }
command -v hf >/dev/null || { echo "download.sh: hf not found (brew install huggingface-cli)" >&2; exit 1 }
mkdir -p "$DEST"
echo "download.sh: $REPO -> $DEST"
hf download "$REPO" --local-dir "$DEST" || echo "download.sh: hf download exited $?; checking what arrived" >&2
for round in 1 2 3; do
  bad=("${(@f)$(/usr/bin/python3 "$HERE/verify_download.py" "$REPO" "$DEST" --list-bad)}")
  bad=(${bad:#})   # drop empty lines
  (( ${#bad} == 0 )) && { /usr/bin/python3 "$HERE/verify_download.py" "$REPO" "$DEST"; exit 0 }
  echo "download.sh: round $round: ${#bad} file(s) missing or wrong size: ${bad[*]}" >&2
  for f in $bad; do rm -f "$DEST/$f"; done
  hf download "$REPO" $bad --local-dir "$DEST" --force-download || true
done
/usr/bin/python3 "$HERE/verify_download.py" "$REPO" "$DEST"
echo "download.sh: still incomplete after 3 repair rounds" >&2
exit 1
