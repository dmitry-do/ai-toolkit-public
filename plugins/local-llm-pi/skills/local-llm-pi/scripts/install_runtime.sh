#!/bin/zsh
# Install the runtime into LLM_HOME: launcher scripts in bin/, a Python 3.11 venv with the pinned
# mlx-vlm in .venv-vlm/, and logs/ and run/. Safe to re-run (updates scripts, keeps the venv
# unless --reinstall).
#   install_runtime.sh LLM_HOME [--reinstall | --no-venv]
# --no-venv: only the scripts, for a Mac that runs every model on Splash or sushi.
# Needs uv (brew install uv); uv fetches Python 3.11 itself if it is missing.
# Checks at the end: mlx imports, Metal is visible, and mlx-vlm knows the model types the skill uses.
emulate -L zsh
set -e
HERE="${0:A:h}"
H="${1:?usage: install_runtime.sh LLM_HOME [--reinstall]}"
H="${H:A}"
mkdir -p "$H/bin" "$H/logs" "$H/run/sessions"
for f in llm-server.sh pi-local.sh mlx_vlm_server.py; do
  install -m 755 "$HERE/$f" "$H/bin/$f"
done
echo "install_runtime: scripts -> $H/bin"
[[ "$2" == --no-venv ]] && exit 0
command -v uv >/dev/null || { echo "install_runtime: uv not found (brew install uv)" >&2; exit 1 }
if [[ "$2" == --reinstall ]]; then rm -rf "$H/.venv-vlm"; fi
if [[ ! -x "$H/.venv-vlm/bin/python" ]]; then
  uv venv --python 3.11 "$H/.venv-vlm"
fi
uv pip install --python "$H/.venv-vlm/bin/python" -r "$HERE/../assets/requirements-vlm.txt"
"$H/.venv-vlm/bin/python" - <<'EOF'
import importlib, mlx.core as mx
info = mx.device_info()
print("install_runtime: mlx %s, Metal device %s, recommended working set %.1f GiB"
      % (mx.__version__, info.get("device_name", "?"), info["max_recommended_working_set_size"] / 2**30))
from mlx_vlm.utils import MODEL_REMAPPING
need = {"qwen3_5": "qwen3_5", "qwen4_exp": "qwen4_exp", "inkling2": "inkling2", "inkling2_loop": "inkling2"}
missing = []
for mt, mod in need.items():
    mod = MODEL_REMAPPING.get(mt, mod)
    try:
        importlib.import_module("mlx_vlm.models.%s" % mod)
    except Exception as e:
        missing.append("%s (%s)" % (mt, e))
print("install_runtime: mlx-vlm model types OK" if not missing else "install_runtime: MISSING " + ", ".join(missing))
EOF
