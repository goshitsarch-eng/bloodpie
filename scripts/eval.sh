#!/bin/sh
# Bloodpie scenario evals (Pi `packages/evals`, local subset): drives the real
# binary through offline faux-provider scenarios and checks observable output.
# Live-model + Docker evals run the same scenarios under BLOODPIE_HTTP=1.
set -u
ROOT="$(pwd)"
BIN="$(readlink -f "${1:-./bloodpie}")"
PASS=0; FAIL=0
check() { # name expected-substring actual
  case "$3" in
    *"$2"*) PASS=$((PASS+1)); echo "PASS $1" ;;
    *) FAIL=$((FAIL+1)); echo "FAIL $1 (want [$2], got [$(echo "$3" | head -c 160)])" ;;
  esac
}

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
export HOME="$WORK/home"
export BLOODPIE_HTTP=0
mkdir -p "$HOME/.bloodpie/agent"
printf '{"%s":true}' "$WORK" > "$HOME/.bloodpie/agent/trust.json"
cd "$WORK"
printf 'alpha\nbeta\n' > data.txt
mkdir -p .bloodpie/extensions .bloodpie/prompts
cat > .bloodpie/extensions/ask.lua <<'LUA'
decls_json = '[{"name":"ask","description":"ask user","params":"{}"}]'
handlers = { ask = function(args) local ok = ui_confirm("Proceed?", "really"); if ok then return "confirmed=yes" else return "confirmed=no" end end }
LUA
cat > .bloodpie/extensions/present.lua <<'LUA'
decls_json = '[{"name":"present","description":"present ui","params":"{}"}]'
handlers = { present = function(args) ui_set_status("mode", "on"); ui_set_title("T"); ui_set_widget("w1", "line-a"); ui_notify("hi-note"); local t = ui_editor("Edit", "draft"); return "edited text: " .. t end }
LUA
cat > .bloodpie/extensions/demo.lua <<'LUA'
decls_json = '[{"name":"rev","description":"reverse","params":"{}"}]'
handlers = { rev = function(args) return string.reverse(args:match('"text"%s*:%s*"(.-)"') or "") end }
LUA
cat > .bloodpie/extensions/router.lua <<'LUA'
decls_json = '[]'
handlers = {}
virtual_models_json = '[{"provider":"router","id":"auto","name":"Auto","thinkingLevels":["low","high"]}]'
function route_virtual(req) return '{"model":"faux/faux-1","thinkingLevel":"low","state":{"n":7}}' end
LUA
cat > .bloodpie/extensions/appender.lua <<'LUA'
decls_json = '[{"name":"note","description":"append","params":"{}"}]'
handlers = { note = function(args) append_entry("checkpoint", '{"step":1}'); append_custom_message("hint", "remember", "true"); return "noted" end }
LUA
printf 'Do %s now' '$1' > .bloodpie/prompts/act.md
cat > .bloodpie/mcp.json <<EOF
{"mcpServers":{"fake":{"command":"python3","args":["$ROOT/scripts/fake_mcp.py"],"exposure":"direct"}}}
EOF

check print-mode "faux(faux-1): hello"          "$("$BIN" --no-session -p "hello")"
check json-mode  '"type":"agent_settled"'      "$("$BIN" --no-session --mode json "hi")"
check json-deltas '"type":"message_update"'    "$("$BIN" --no-session --mode json "hi")"
check bash-tool  "tool-result: 42"              "$("$BIN" --no-session -p 'tool:bash echo 42')"
check read-tool  "tool-result: alpha"          "$("$BIN" --no-session -p 'tool:read data.txt')"
check edit-tool  "Successfully replaced 1 block(s) in data.txt." "$("$BIN" --no-session -p 'tool:call edit {"path":"data.txt","oldText":"beta","newText":"gamma"}')"
python3 "$ROOT/scripts/fake_llama.py" &
LLAMA_PID=$!
sleep 1
llama_out=$(printf '/llama load m1\n/quit\n' | LLAMA_BASE_URL=http://127.0.0.1:18777 "$BIN" --repl -a 2>/dev/null | grep -c 'm1 \[loaded\]')
llama_models=$(cd "$ROOT" && LLAMA_BASE_URL=http://127.0.0.1:18777 "$BIN" --list-models fake-llama | awk 'NR==2 {print $1 "/" $2}')
kill $LLAMA_PID 2>/dev/null
check llama       "1"                         "$llama_out"
check llama-cat   "llama.cpp/fake-llama-7b"   "$llama_models"
check mcp-tool   "echo:eval-1"                 "$("$BIN" --no-session -p 'tool:call mcp__fake__echo {"text":"eval-1"}')"
check virtual    "faux(faux-1): routed"       "$("$BIN" --no-session --model router/auto -p "routed")"
mkdir -p "$WORK/appsess"
"$BIN" --tools +note --session-dir "$WORK/appsess" -p 'tool:call note {}' >/dev/null 2>&1
check append      '"customType":"checkpoint"'   "$(cat "$WORK"/appsess/*/*.jsonl 2>/dev/null)"
check append-cm   '"type":"custom_message"'     "$(cat "$WORK"/appsess/*/*.jsonl 2>/dev/null)"
check extension  "tool-result: cba"            "$("$BIN" --no-session -p 'tool:call rev {"text":"abc"}')"
# Arguments that are not a JSON object never reach the tool (Pi validateToolArguments).
check extension-bad-arguments 'Invalid arguments for tool "rev"' "$("$BIN" --no-session -p 'tool:call rev abc')"
check template   "Do the-thing now"            "$("$BIN" --no-session -p '/act the-thing')"
check codemode   "Script completed"            "$("$BIN" --no-session --tools +codemode -p 'tool:call codemode {"code":"text(1+1)"}')"
check rpc        '"type":"agent_settled"'      "$(printf '{"id":"1","type":"prompt","message":"rpc"}\n' | "$BIN" --mode rpc --no-session)"
check rpc-tree   '"leafId":"e3"'             "$(python3 - "$BIN" <<'PY'
import subprocess, sys
p = subprocess.Popen([sys.argv[1], "--mode", "rpc", "--no-session"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
p.stdin.write('{"id":"1","type":"prompt","message":"hi"}\n')
p.stdin.flush()
sent = False
for line in p.stdout:
    sys.stdout.write(line)
    if not sent and '"agent_settled"' in line:
        p.stdin.write('{"id":"2","type":"get_tree"}\n')
        p.stdin.flush()
        p.stdin.close()
        sent = True
if not sent:
    p.stdin.close()
p.wait(timeout=15)
PY
)"
check rpc-fork   '"command":"fork"'          "$(printf '%s\n%s\n' '{"id":"1","type":"prompt","message":"hi"}' '{"id":"2","type":"fork","entryId":"e1"}' | "$BIN" --mode rpc --no-session)"
check rpc-present '"method":"setStatus"'       "$(printf '%s\n%s\n' '{"id":"1","type":"prompt","message":"tool:call present {}"}' '{"type":"extension_ui_response","id":"ui-5","value":"hello-edited"}' | "$BIN" --mode rpc --no-session)"
check rpc-editor "edited text: hello-edited"  "$(printf '%s\n%s\n' '{"id":"1","type":"prompt","message":"tool:call present {}"}' '{"type":"extension_ui_response","id":"ui-5","value":"hello-edited"}' | "$BIN" --mode rpc --no-session)"
check rpc-dialog "tool-result: confirmed=yes"   "$(printf '%s\n%s\n%s\n' '{"id":"1","type":"prompt","message":"tool:call ask {}"}' '{"id":"2","type":"get_state"}' '{"type":"extension_ui_response","id":"ui-1","confirmed":true}' | "$BIN" --mode rpc --no-session)"
check repl-dialog "tool-result: confirmed=yes"  "$(printf '%s\n%s\n%s\n' 'tool:call ask {}' 'y' '/quit' | "$BIN" --repl --no-session)"
check default-dialog "tool-result: confirmed=no" "$("$BIN" --no-session -p 'tool:call ask {}')"
check models     "anthropic/claude-sonnet"     "$(cd "$ROOT" && "$BIN" --list-models claude-sonnet | awk 'NR==2 {print $1 "/" $2}')"

echo "evals: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
