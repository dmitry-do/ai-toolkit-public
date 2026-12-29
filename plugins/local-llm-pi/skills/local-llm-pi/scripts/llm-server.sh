#!/bin/zsh
# Start, stop or inspect the one model server this setup runs (127.0.0.1, port from llm.json).
#   llm-server.sh start KEY [extra server args...]   load model KEY from llm.json, wait until ready
#   llm-server.sh stop                               stop the server this script started
#   llm-server.sh status                             JSON: key, pid, model, footprint
#   llm-server.sh up                                 exit 0 if a server answers on the port
#   llm-server.sh key                                print the key of the model the server holds
# Config: $LLM_HOME/llm.json (LLM_HOME defaults to this script's parent folder's parent).
# A model's "backend" picks the server: "mlx-vlm" (default), "sushi" (`sushi serve`) or "splash"
# (`splash serve`).
# Only one model fits in memory at a time: `start` with a server already up exits 0 if it holds
# KEY and 3 if it holds another model. Extra args (e.g. --kv-bits 8) are for tuning runs; they
# replace the model's server_args from llm.json.
# The server runs in its own session (setsid), so Ctrl-C in one terminal does not kill a server
# other pi sessions share. Logs: $LLM_HOME/logs/mlx-vlm.log, $LLM_HOME/logs/sushi.log,
# $LLM_HOME/logs/splash.log.
emulate -L zsh
LLM_HOME="${LLM_HOME:-${0:A:h:h}}"
CONF="$LLM_HOME/llm.json"
RUN="$LLM_HOME/run"
LOG="$LLM_HOME/logs/mlx-vlm.log"
[[ -f "$CONF" ]] || { echo "llm-server: no config at $CONF" >&2; exit 1 }
mkdir -p "$RUN" "${LOG:h}"
PORT=$(jq -r '.port // 8092' "$CONF")
URL="http://127.0.0.1:$PORT"
health() { curl -sf --max-time 2 "$URL/health" 2>/dev/null }
# sushi answers /health with 503 while it loads, so `curl -f` alone would miss a loading server.
up() { [[ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 "$URL/health" 2>/dev/null)" == (200|503) ]] }
pid() { [[ -f "$RUN/server.pid" ]] && cat "$RUN/server.pid" }
alive() { local p; p=$(pid); [[ -n "$p" ]] && kill -0 "$p" 2>/dev/null }
backend_of() { jq -r --arg k "$1" '.models[$k].backend // "mlx-vlm"' "$CONF" }
key_for() {
  [[ -n "$1" ]] || return
  jq -r --arg p "$1" '.models | to_entries[] | select(.value.path == $p or (.value.path | endswith("/" + $p))) | .key' "$CONF" | head -1
}
# The model path the server holds or loads. mlx-vlm: /health names it. sushi: the loaded or
# loading row of /v1/models. Otherwise the key this script wrote, while its process lives.
served_key() {
  local p k
  p=$(health | jq -r '.loaded_model // .model_load_progress.model // empty' 2>/dev/null)
  [[ -z "$p" ]] && p=$(curl -sf --max-time 2 "$URL/v1/models" 2>/dev/null | jq -r \
    '([.data[]? | select(.state == "loaded" or .state == "loading")][0] // (.data[0] | select(.owned_by == "splash"))) | (.path // .root // .id) // empty' 2>/dev/null)
  k=$(key_for "$p")
  [[ -z "$k" ]] && alive && k=$(cat "$RUN/server.key" 2>/dev/null)
  print -r -- "$k"
}
ready() {
  # Splash listens before its engine is ready; /ready is 200 once it takes requests.
  if [[ "$(backend_of "$1")" == splash ]]; then curl -sf -o /dev/null --max-time 2 "$URL/ready"
  elif [[ "$(backend_of "$1")" == sushi ]]; then health | grep -q '"status": *"ok"'
  else health | grep -q '"model_ready": *true'; fi
}

case "$1" in
start)
  KEY="$2"; shift 2
  MODEL=$(jq -r --arg k "$KEY" '.models[$k].path // empty' "$CONF")
  [[ -n "$MODEL" ]] || { echo "llm-server: no model '$KEY' in $CONF (have: $(jq -r '.models|keys_unsorted|join(", ")' "$CONF"))" >&2; exit 1 }
  BACKEND=$(backend_of "$KEY")
  if up; then
    cur=$(served_key)
    # Same model: fall through and wait until it is ready (another session may still be loading it).
    [[ "$cur" == "$KEY" ]] || { echo "llm-server: server on :$PORT holds ${cur:-an unknown model}" >&2; exit 3 }
  else
    [[ -f "$MODEL/config.json" ]] || { echo "llm-server: no model at $MODEL" >&2; exit 1 }
    if (( $# )); then args=("$@"); else args=("${(@f)$(jq -r --arg k "$KEY" '.models[$k].server_args[]?' "$CONF")}"); args=(${args:#}); fi
    maxtok=$(jq -r --arg k "$KEY" '.models[$k].max_tokens // 16384' "$CONF")
    if [[ "$BACKEND" == sushi ]]; then
      SLOG="$LLM_HOME/logs/sushi.log"
      sushi=$(jq -r '.sushi_bin // "sushi"' "$CONF")
      [[ "$sushi" == /* ]] || sushi=$(whence -p "$sushi")
      [[ -x "$sushi" ]] || { echo "llm-server: sushi not found (brew install beamivalice/tap/sushi)" >&2; exit 1 }
      echo "llm-server: starting $KEY on :$PORT with sushi (${MODEL:t}${args:+; ${args[*]}}) ..." >&2
      print -r -- "=== $(date '+%F %T') start $KEY ${args[*]}" >> "$SLOG"
      # --no-update-check: Homebrew updates sushi, and a launch should not ask GitHub or Hugging Face.
      # sushi sizes its own memory and prompt cache, so no MLX_* or APC_* variables apply.
      # --log-file off: sushi then writes its log to stdout, so one file holds the boot errors too.
      /usr/bin/perl -MPOSIX -e 'POSIX::setsid(); exec @ARGV or die "exec: $!"' \
        "$sushi" serve --model "$MODEL" --host 127.0.0.1 --port "$PORT" --max-tokens "$maxtok" \
        --no-update-check --log-file off "${args[@]}" \
        >>"$SLOG" 2>&1 </dev/null &!
      echo $! > "$RUN/server.pid"; echo "$KEY" > "$RUN/server.key"
    elif [[ "$BACKEND" == splash ]]; then
      SLOG="$LLM_HOME/logs/splash.log"
      splash=$(jq -r '.splash_bin // "splash"' "$CONF")
      [[ "$splash" == /* ]] || splash=$(whence -p "$splash")
      [[ -x "$splash" ]] || { echo "llm-server: splash not found (brew install incoai/tap/splash)" >&2; exit 1 }
      draft=$(jq -r --arg k "$KEY" '.models[$k].draft_path // empty' "$CONF")
      [[ -z "$draft" || -f "$draft/config.json" ]] || { echo "llm-server: no draft model at $draft" >&2; exit 1 }
      echo "llm-server: starting $KEY on :$PORT with splash (${MODEL:t}${args:+; ${args[*]}}) ..." >&2
      print -r -- "=== $(date '+%F %T') start $KEY ${args[*]}" >> "$SLOG"
      # The API reports ORG/NAME, the last two parts of the path, so key_for finds the model.
      # --model-dir and a local draft: nothing is asked of the Hub, and no update changes the weights.
      # --idle-release off: the last pi session stops the server, so it need not unload by itself.
      # --persistent-cache: a conversation stays cached when the server stops and starts again.
      /usr/bin/perl -MPOSIX -e 'POSIX::setsid(); exec @ARGV or die "exec: $!"' \
        "$splash" serve --model "${MODEL:h:t}/${MODEL:t}" --model-dir "$MODEL" ${draft:+--draft-model} ${draft:+"$draft"} \
        --host 127.0.0.1 --port "$PORT" --idle-release off --persistent-cache \
        --cache-dir "$LLM_HOME/cache/splash" --max-cache-disk "$(jq -r '.splash_cache_gb // 32' "$CONF")G" "${args[@]}" \
        >>"$SLOG" 2>&1 </dev/null &!
      echo $! > "$RUN/server.pid"; echo "$KEY" > "$RUN/server.key"
    else
      step=$(jq -r --arg k "$KEY" '.models[$k].prefill_step // 512' "$CONF")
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
  fi
  [[ "$BACKEND" == (sushi|splash) ]] && LOG="$LLM_HOME/logs/$BACKEND.log"
  [[ -t 2 ]] && echo -n "llm-server: loading $KEY" >&2
  for i in {1..600}; do
    ready "$KEY" && { [[ -t 2 ]] && echo >&2; exit 0 }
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
    # Splash's engine, which holds the model, is a child of the server process: add the children.
    ps=(-p "$p"); for c in $(pgrep -P "$p"); do ps+=(-p "$c"); done
    fp=$(footprint "${ps[@]}" -f bytes 2>/dev/null | awk '/phys_footprint:/{s+=$2} END{if (s) printf "%d", s}')
    peak=$(footprint "${ps[@]}" -f bytes 2>/dev/null | awk '/phys_footprint_peak:/{s+=$2} END{if (s) printf "%d", s}')
  else p=null; fi
  sk=$(served_key)
  jq -n --arg key "$sk" --arg mp "$(jq -r --arg k "$sk" '.models[$k].path // empty' "$CONF")" \
        --argjson pid "${p:-null}" --argjson fp "${fp:-null}" --argjson peak "${peak:-null}" \
        --argjson h "$(health || echo null)" \
        '{key: $key, pid: $pid, footprint_bytes: $fp, footprint_peak_bytes: $peak,
          model: ($h.loaded_model // (if $mp == "" then null else $mp end)),
          ready: ($h.model_ready // ($h.status == "ok"))}' ;;
up)
  up ;;
key)
  served_key ;;
*)
  sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
