#!/bin/zsh
# Print this Mac's hardware and tool state as JSON (one object on stdout).
#   detect_hw.sh [DISK_PATH] [VENV_PYTHON]
# DISK_PATH: where models will go (free space is measured there; default $HOME).
# VENV_PYTHON: an mlx venv's python; if given, also reports MLX's recommended working set
#              (the GPU memory macOS lets one process wire, which is what really caps a model).
# GPU cap: iogpu.wired_limit_mb = 0 means the macOS default (about 2/3 to 3/4 of RAM).
# proposed_cap_mb: RAM minus a reserve for macOS and apps (6 GiB up to 96 GB of RAM, RAM/16 above),
# the value the skill offers to set with a LaunchDaemon (36 GB Mac -> 30720 MB).
emulate -L zsh
DISK="${1:-$HOME}"
VPY="${2:-}"
mkdir -p "$DISK" 2>/dev/null
ram=$(sysctl -n hw.memsize)
chip=$(sysctl -n machdep.cpu.brand_string)
model=$(sysctl -n hw.model)
wired=$(sysctl -n iogpu.wired_limit_mb 2>/dev/null || echo 0)
cores=$(sysctl -n hw.perflevel0.physicalcpu 2>/dev/null || echo 0)
ecores=$(sysctl -n hw.perflevel1.physicalcpu 2>/dev/null || echo 0)
gpu_cores=$(ioreg -rc AGXAccelerator 2>/dev/null | awk -F'= ' '/"gpu-core-count"/{print $2; exit}')
free_kb=$(df -k "$DISK" | awk 'NR==2{print $4}')
macos=$(sw_vers -productVersion)
arch=$(uname -m)
ram_gib=$(( ram / 1073741824 ))
if (( ram_gib <= 96 )); then reserve=6; else reserve=$(( ram_gib / 16 )); fi
proposed=$(( (ram_gib - reserve) * 1024 ))
rec=null
if [[ -n "$VPY" && -x "$VPY" ]]; then
  rec=$("$VPY" -c 'import mlx.core as mx; print(int(mx.device_info()["max_recommended_working_set_size"]))' 2>/dev/null || echo null)
fi
have() { command -v "$1" >/dev/null 2>&1 && echo true || echo false }
cat <<EOF
{
  "chip": "$chip",
  "model": "$model",
  "arch": "$arch",
  "macos": "$macos",
  "perf_cores": $cores,
  "eff_cores": $ecores,
  "gpu_cores": ${gpu_cores:-null},
  "ram_bytes": $ram,
  "ram_gib": $ram_gib,
  "wired_limit_mb": $wired,
  "recommended_working_set_bytes": $rec,
  "proposed_cap_mb": $proposed,
  "disk_path": "$DISK",
  "disk_free_bytes": $(( free_kb * 1024 )),
  "tools": {
    "brew": $(have brew), "jq": $(have jq), "hf": $(have hf), "uv": $(have uv),
    "pi": $(have pi), "footprint": $(have footprint), "git": $(have git)
  }
}
EOF
