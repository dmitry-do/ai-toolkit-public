#!/bin/zsh
# `pi` on a local model served by mlx_vlm.server, sushi or Splash (OpenAI API with tool calls; no proxy needed).
#   pi [pi args...]          zsh function in ~/.zshrc calls this
# If the server is up, pi uses whatever model it holds (two models do not fit in memory). If not,
# it asks which model in llm.json to load (or takes LLM=<key>; with no terminal, loads the default).
# Every session registers in run/sessions/; the last one to exit stops the server (KEEP=1 keeps it).
# Subcommands, --help/--version and an explicit --model/--provider go straight to plain pi.
# Env: LLM (model key), THINK (pi thinking level, default from llm.json), KEEP, LLM_HOME.
emulate -L zsh
LLM_HOME="${LLM_HOME:-${0:A:h:h}}"
CONF="$LLM_HOME/llm.json"
PI_BIN="${PI_BIN:-$(jq -r '.pi_bin // "pi"' "$CONF" 2>/dev/null)}"
[[ "$PI_BIN" == /* ]] || PI_BIN=$(whence -p "$PI_BIN")

case "$1" in
  install|remove|uninstall|update|list|config|auth|mcp|-h|--help|-v|--version|--export|--list-models)
    exec "$PI_BIN" "$@" ;;
esac
for a in "$@"; do
  [[ "$a" == --model || "$a" == --model=* || "$a" == --provider || "$a" == --provider=* ]] && exec "$PI_BIN" "$@"
done
[[ -f "$CONF" ]] || { echo "pi-local: no config at $CONF" >&2; exit 1 }

SRV="$LLM_HOME/bin/llm-server.sh"
RUN="$LLM_HOME/run"
PORT=$(jq -r '.port // 8092' "$CONF")
PROVIDER=$(jq -r '.pi_provider // "mlx-local"' "$CONF")
keys=("${(@f)$(jq -r '.models | keys_unsorted[]' "$CONF")}")
DEFAULT=$(jq -r '.default // (.models | keys_unsorted[0])' "$CONF")
mget() { jq -r --arg k "$1" ".models[\$k].$2 // empty" "$CONF" }

# Register first, so a concurrent last-one-out does not stop the server under us.
mkdir -p "$RUN/sessions"
touch "$RUN/sessions/$$"
cleanup() {
  rm -f "$RUN/sessions/$$"
  [[ -n "$KEEP" ]] && return
  local f live=0
  for f in "$RUN/sessions"/*(N); do
    if kill -0 "${f:t}" 2>/dev/null; then live=1; else rm -f "$f"; fi
  done
  (( live )) || "$SRV" stop
}
trap cleanup EXIT
trap 'exit 130' INT TERM
trap 'exit 129' HUP

if "$SRV" up; then
  KEY=$("$SRV" key)
  [[ -n "$KEY" ]] || { echo "pi-local: the server on :$PORT holds a model not in $CONF" >&2; exit 1 }
  if [[ -n "$LLM" && "$LLM" != "$KEY" ]]; then
    echo "pi-local: $(mget $KEY pi_name) is already loaded, so using it, not $LLM." >&2
    echo "          To switch, exit the other pi sessions (or: $SRV stop)." >&2
  fi
else
  KEY="$LLM"
  if [[ -z "$KEY" ]]; then
    if (( ${#keys} == 1 )); then
      KEY=$keys[1]
    elif ( : </dev/tty ) 2>/dev/null; then
      { print "pi-local: no model loaded. Which one?"
        i=1; d=1
        for k in $keys; do print "  $i) $(mget $k menu)"; [[ $k == $DEFAULT ]] && d=$i; (( i++ )); done
        print -n "Model [$d]: " } >/dev/tty
      ans=""; read -r ans </dev/tty
      if [[ -z "$ans" ]]; then KEY=$DEFAULT
      elif [[ "$ans" == <-> ]] && (( ans >= 1 && ans <= ${#keys} )); then KEY=$keys[$ans]
      elif (( ${keys[(Ie)${ans:l}]} )); then KEY=${ans:l}
      else echo "pi-local: no such choice: $ans" >&2; exit 1; fi
    else
      KEY=$DEFAULT   # no terminal (e.g. a script)
    fi
  fi
  [[ -n "$(mget "$KEY" path)" ]] || { echo "pi-local: LLM must be one of: ${(j:, :)keys}; not '$KEY'" >&2; exit 1 }
  # The MLX-Serve app (:11234) holding a model as well would not leave room for this one.
  busy=$(curl -sf --max-time 2 http://127.0.0.1:11234/v1/models 2>/dev/null | jq -r '[.data[] | select(.loaded) | .id] | join(", ")' 2>/dev/null)
  [[ -n "$busy" ]] && echo "pi-local: warning: MLX-Serve also has $busy loaded; memory may run out." >&2
  # So does a sushi server on its own default port (`sushi serve`, `sushi run`, sushibar).
  busy=$(curl -sf --max-time 2 http://127.0.0.1:12345/v1/models 2>/dev/null | jq -r '[.data[] | select(.state == "loaded" or .state == "loading") | .id] | join(", ")' 2>/dev/null)
  [[ -n "$busy" ]] && echo "pi-local: warning: a sushi server on :12345 also has $busy loaded; memory may run out." >&2
fi
"$SRV" start "$KEY" || exit 1

# While pi runs, let it handle Ctrl-C itself; the wrapper only cleans up after it exits.
trap ':' INT TERM
"$PI_BIN" --provider "$PROVIDER" --model "$(mget "$KEY" pi_name)" \
  --thinking "${THINK:-$(jq -r '.thinking // "minimal"' "$CONF")}" "$@"
