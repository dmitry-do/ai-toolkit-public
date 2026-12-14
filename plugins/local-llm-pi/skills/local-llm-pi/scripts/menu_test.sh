#!/bin/zsh
# End-to-end test of the pi launcher for one model, as a user would run it.
#   menu_test.sh CHOICE [OTHER_KEY]
#     CHOICE     what to type at the launcher's menu (a number or a key), e.g. 2
#     OTHER_KEY  optional: a different model key for the reuse test (default: none, skip it)
# Env: LLM_HOME (required), PI_CODING_AGENT_DIR (optional, to test against another models.json).
# Stop every pi session first: the test needs the server down so the menu appears.
#  1. In a pseudo-terminal (`script`), types CHOICE at the menu and runs `pi -p` with a prompt that
#     can only be answered with a tool call (read a file holding a random secret). KEEP=1.
#  2. Checks the answer holds the secret, and that the server is still up (KEEP).
#  3. Runs pi again without a terminal and LLM=OTHER_KEY: it must reuse the loaded model and say so.
#  4. That run exits without KEEP, so the server must stop.
# Exit 0 only if every check passes. Transcript: $LLM_HOME/logs/menu_test.log.
emulate -L zsh
CHOICE="$1"; OTHER="$2"
[[ -n "$CHOICE" && -n "$LLM_HOME" ]] || { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 2 }
CONF="$LLM_HOME/llm.json"; PORT=$(jq -r '.port // 8092' "$CONF")
LAUNCH="$LLM_HOME/bin/pi-local.sh"
LOG="$LLM_HOME/logs/menu_test.log"; mkdir -p "${LOG:h}"; : > "$LOG"
health() { curl -sf --max-time 2 "http://127.0.0.1:$PORT/health" }
fail=0
check() { if eval "$2"; then print "PASS  $1"; else print "FAIL  $1"; fail=1; fi }

health >/dev/null && { echo "menu_test: a server is already up on :$PORT; exit pi sessions or run llm-server.sh stop" >&2; exit 2 }
work=$(mktemp -d); secret="kiwi-$RANDOM-$RANDOM-$(date +%s)"
print -r -- "$secret" > "$work/secret.txt"
prompt='Use your read tool (or a bash cat) on the file secret.txt in the current directory, then reply with its exact contents and nothing else.'

# 1. Menu in a pty. The answer goes in through a pipe whose writer stays alive until the launcher
#    has finished (it touches $work/done): at EOF on stdin, `script` would send ^D and end the
#    session. (A FIFO as stdin fails: "tcgetattr/ioctl: Operation not supported".)
t0=$(date +%s)
{ print -r -- "$CHOICE"
  while [[ ! -f "$work/done" ]] && (( $(date +%s) - t0 < 1800 )); do sleep 1; done
} | script -q "$LOG" /bin/zsh -c \
  "cd ${(q)work} && KEEP=1 LLM_HOME=${(q)LLM_HOME} ${(q)LAUNCH} -p ${(q)prompt}; touch done; print __MENU_TEST_DONE__" \
  >/dev/null 2>&1
key=$(health | jq -r '.loaded_model' | xargs -I{} jq -r --arg p {} '.models|to_entries[]|select(.value.path==$p)|.key' "$CONF")
print "menu choice '$CHOICE' loaded: ${key:-nothing} ($(( $(date +%s) - t0 )) s)"
check "menu appeared" "grep -q 'Which one' '$LOG'"
check "answer holds the secret from secret.txt (tool call worked)" "grep -q '$secret' '$LOG'"
check "server still up after exit with KEEP=1" "health >/dev/null"

# 3-4. Reuse without a terminal; no KEEP, so this last session stops the server.
if [[ -n "$OTHER" && -n "$key" ]]; then
  out=$(cd "$work" && LLM="$OTHER" "$LAUNCH" -p "Reply with the single word: ready" </dev/null 2>&1)
  print -r -- "$out" >> "$LOG"
  check "second run reused $key instead of loading $OTHER" "print -r -- \"\$out\" | grep -q 'already loaded'"
else
  ( cd "$work" && "$LAUNCH" -p "Reply with the single word: ready" </dev/null >>"$LOG" 2>&1 )
fi
sleep 2
check "server stopped after the last session" "! health >/dev/null"
rm -rf "$work"
exit $fail
