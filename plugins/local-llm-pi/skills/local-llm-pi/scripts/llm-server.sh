#!/bin/zsh
# Start, stop or inspect the one mlx_vlm.server this setup runs (127.0.0.1, port from llm.json).
#   llm-server.sh start KEY [extra mlx_vlm.server args...]   load model KEY from llm.json, wait until ready
#   llm-server.sh stop                                       stop the server this script started
#   llm-server.sh status                                     JSON: key, pid, model, footprint
# Config: $LLM_HOME/llm.json (LLM_HOME defaults to this script's parent folder's parent).
# Only one model fits in memory at a time: `start` with a server already up exits 0 if it holds
# KEY and 3 if it holds another model. Extra args (e.g. --kv-bits 8) are for tuning runs; they
# replace the model's server_args from llm.json.
# The server runs in its own session (setsid), so Ctrl-C in one terminal does not kill a server
# other pi sessions share. Log: $LLM_HOME/logs/mlx-vlm.log.
emulate -L zsh
LLM_HOME="${LLM_HOME:-${0:A:h:h}}"
CONF="$LLM_HOME/llm.json"
RUN="$LLM_HOME/run"
LOG="$LLM_HOME/logs/mlx-vlm.log"
[[ -f "$CONF" ]] || { echo "llm-server: no config at $CONF" >&2; exit 1 }
mkdir -p "$RUN" "${LOG:h}"
PORT=$(jq -r '.port // 8092' "$CONF")
health() { curl -sf --max-time 2 "http://127.0.0.1:$PORT/health" 2>/dev/null }
ready() { health | grep -q '"model_ready": *true' }
served() { health | jq -r '.loaded_model // .model_load_progress.model // empty' 2>/dev/null }
key_for() { jq -r --arg p "$1" '.models | to_entries[] | select(.value.path == $p) | .key' "$CONF" | head -1 }
pid() { [[ -f "$RUN/server.pid" ]] && cat "$RUN/server.pid" }

case "$1" in
start)
  KEY="$2"; shift 2
  MODEL=$(jq -r --arg k "$KEY" '.models[$k].path // empty' "$CONF")
  [[ -n "$MODEL" ]] || { echo "llm-server: no model '$KEY' in $CONF (have: $(jq -r '.models|keys_unsorted|join(", ")' "$CONF"))" >&2; exit 1 }
  if health >/dev/null; then
    cur=$(key_for "$(served)")
    # Same model: fall through and wait until it is ready (another session may still be loading it).
    [[ "$cur" == "$KEY" ]] || { echo "llm-server: server on :$PORT holds ${cur:-an unknown model}" >&2; exit 3 }
  else
    [[ -f "$MODEL/config.json" ]] || { echo "llm-server: no model at $MODEL" >&2; exit 1 }
    if (( $# )); then args=("$@"); else args=("${(@f)$(jq -r --arg k "$KEY" '.models[$k].server_args[]?' "$CONF")}"); args=(${args:#}); fi
    step=$(jq -r --arg k "$KEY" '.models[$k].prefill_step // 512' "$CONF")
    maxtok=$(jq -r --arg k "$KEY" '.models[$k].max_tokens // 16384' "$CONF")
    vpy=$(jq -r '.venv_python' "$CONF")
    echo "llm-server: starting $KEY on :$PORT (${MODEL:t}; step $step${args:+; ${args[*]}}) ..." >&2
    print -r -- "=== $(date '+%F %T') start $KEY ${args[*]}" >> "$LOG"
    # APC_MEMORY_RESERVE_GB: without it, mlx-vlm keeps 1/10 of the GPU working set free (12 GiB on a
    # 120 GiB cap). Next to 104 GiB of weights, every cached turn then failed with APCAdmissionError.
    # llm_config.py init sets apc.reserve_gb to min(4, cap/10).
    apc_reserve=$(jq -r '.apc.reserve_gb // empty' "$CONF")
    [[ -n "$apc_reserve" && -z "$APC_MEMORY_RESERVE_GB" ]] && export APC_MEMORY_RESERVE_GB=$apc_reserve
    # MLX_CACHE_LIMIT_GB: buffer-pool cap (mlx_vlm_server.py). APC_*: prompt cache, off by default
    # in mlx-vlm; the disk cap is per model+settings folder under APC_DISK_PATH. MLX_VLM_TOKEN_QUEUE_TIMEOUT: a cold long prefill sends no token for many minutes.
    MLX_CACHE_LIMIT_GB=$(jq -r '.mlx_cache_gb // 2' "$CONF") \
    MLX_VLM_TOKEN_QUEUE_TIMEOUT=$(jq -r '.token_queue_timeout // 3600' "$CONF") \
    APC_ENABLED=${APC_ENABLED:-1} APC_MEMORY_MAX_GB=$(jq -r '.apc.mem_gb // 2' "$CONF") APC_DISK_MAX_GB=$(jq -r '.apc.disk_gb // 20' "$CONF") \
    APC_DISK_PATH=$(jq -r --arg d "$LLM_HOME/cache/apc" '.apc.disk_path // $d' "$CONF") \
      /usr/bin/perl -MPOSIX -e 'POSIX::setsid(); exec @ARGV or die "exec: $!"' \
        "$vpy" "$LLM_HOME/bin/mlx_vlm_server.py" --model "$MODEL" --host 127.0.0.1 --port "$PORT" \
        --prefill-step-size "$step" --max-tokens "$maxtok" "${args[@]}" \
      >>"$LOG" 2>&1 </dev/null &!
    echo $! > "$RUN/server.pid"; echo "$KEY" > "$RUN/server.key"
  fi
  [[ -t 2 ]] && echo -n "llm-server: loading $KEY" >&2
  for i in {1..600}; do
    ready && { [[ -t 2 ]] && echo >&2; exit 0 }
    # A model that fails to load leaves the server up and healthy, with the error in preload_failures.
    err=$(health | jq -r '(.preload_failures // {}) | to_entries[0].value.error // empty' 2>/dev/null)
    if [[ -n "$err" ]]; then
      echo "\nllm-server: the model did not load: ${err[1,400]}" >&2
      "$0" stop; exit 1
    fi
    if [[ -n "$(pid)" ]] && ! kill -0 "$(pid)" 2>/dev/null; then
      echo "\nllm-server: server exited while loading; last log lines:" >&2; tail -5 "$LOG" >&2; exit 1
    fi
    [[ -t 2 ]] && echo -n . >&2; sleep 1
  done
  echo "\nllm-server: not ready after 600 s, see $LOG" >&2; exit 1 ;;
stop)
  p=$(pid)
  if [[ -n "$p" ]] && kill -0 "$p" 2>/dev/null; then
    kill "$p"; for i in {1..30}; do kill -0 "$p" 2>/dev/null || break; sleep 1; done
    kill -0 "$p" 2>/dev/null && kill -9 "$p"
  fi
  rm -f "$RUN/server.pid" "$RUN/server.key" ;;
status)
  p=$(pid); fp=null; peak=null
  if [[ -n "$p" ]] && kill -0 "$p" 2>/dev/null; then
    fp=$(footprint -p "$p" -f bytes 2>/dev/null | awk '/phys_footprint:/{print $2; exit}')
    peak=$(footprint -p "$p" -f bytes 2>/dev/null | awk '/phys_footprint_peak:/{print $2; exit}')
  else p=null; fi
  jq -n --arg key "$(cat "$RUN/server.key" 2>/dev/null)" --argjson pid "${p:-null}" \
        --argjson fp "${fp:-null}" --argjson peak "${peak:-null}" --argjson h "$(health || echo null)" \
        '{key: $key, pid: $pid, footprint_bytes: $fp, footprint_peak_bytes: $peak,
          model: ($h.loaded_model // null), ready: ($h.model_ready // false)}' ;;
*)
  sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
