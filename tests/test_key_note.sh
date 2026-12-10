#!/usr/bin/env bash
# run.sh prints a "no Groq key" note. It must stay quiet when the chat backend is
# Ollama, and speak when Groq is the backend and no key is set. CI runs this file
# (pytest does not collect .sh files).   bash tests/test_key_note.sh
set -euo pipefail
cd "$(dirname "$0")/.."
note=scripts/setup/key_note.sh
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
fails=0

# check <name> <expect: note|quiet> <shell LLM_PROVIDER or "-"> <.env lines...>
check() {
  local name="$1" expect="$2" shell_provider="$3"; shift 3
  printf '%s\n' "$@" > "$tmp/env"
  local out
  if [ "$shell_provider" = "-" ]; then
    out="$(env -u LLM_PROVIDER bash "$note" "$tmp/env")"
  else
    out="$(env LLM_PROVIDER="$shell_provider" bash "$note" "$tmp/env")"
  fi
  local got=quiet; [ -n "$out" ] && got=note
  if [ "$got" = "$expect" ]; then echo "ok   $name"; else echo "FAIL $name: expected $expect, got $got"; fails=$((fails + 1)); fi
}

# The shipped defaults: Groq, placeholder key.
cp .env.example "$tmp/env"
out="$(env -u LLM_PROVIDER bash "$note" "$tmp/env")"
if [ -n "$out" ]; then echo "ok   .env.example as shipped prints the note"; else echo "FAIL .env.example as shipped: expected note"; fails=$((fails + 1)); fi

check "groq, no key"                    note  - "LLM_PROVIDER=groq"
check "groq, real-looking key"          quiet - "LLM_PROVIDER=groq" "GROQ_API_KEY=gsk_abc"
check "no provider line, no key"        note  - "JWT_SECRET_KEY=x"
check "ollama"                          quiet - "LLM_PROVIDER=ollama"
check "ollama, trailing comment"        quiet - "LLM_PROVIDER=ollama   # local"
check "ollama, quoted, capitals"        quiet - 'LLM_PROVIDER="Ollama"'
check "ollama, export prefix"           quiet - "export LLM_PROVIDER=ollama"
check "ollama, CRLF line"               quiet - $'LLM_PROVIDER=ollama\r'
check "last line wins: groq then ollama" quiet - "LLM_PROVIDER=groq" "LLM_PROVIDER=ollama"
check "last line wins: ollama then groq" note  - "LLM_PROVIDER=ollama" "LLM_PROVIDER=groq"
check "shell ollama beats .env groq"    quiet ollama "LLM_PROVIDER=groq"
check "shell groq beats .env ollama"    note  groq   "LLM_PROVIDER=ollama"

# run.sh must use this script, not its own copy of the check.
if grep -qE '^[[:space:]]*bash scripts/setup/key_note.sh' run.sh && ! grep -q 'GROQ_API_KEY=gsk_' run.sh; then
  echo "ok   run.sh calls scripts/setup/key_note.sh"
else
  echo "FAIL run.sh does not call scripts/setup/key_note.sh, or still has its own key check"; fails=$((fails + 1))
fi

[ "$fails" -eq 0 ] && echo "all passed" || { echo "$fails failed"; exit 1; }
