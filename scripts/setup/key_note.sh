#!/usr/bin/env bash
# Print run.sh's "no Groq key" note, unless the chat backend is a local Ollama
# server, which needs no key.
#   scripts/setup/key_note.sh [path/to/.env]
# The provider is read as the API reads it (nim_client._provider_defaults after
# load_dotenv): a non-empty variable already in the shell wins over .env, and
# otherwise the last LLM_PROVIDER line in .env wins. A trailing "# comment" is
# dropped, then quotes, spaces and case are ignored.
set -euo pipefail
env_file="${1:-.env}"

provider="${LLM_PROVIDER:-}"
if [ -z "$provider" ] && [ -f "$env_file" ]; then
  provider="$(sed -n -E 's/^[[:space:]]*(export[[:space:]]+)?LLM_PROVIDER[[:space:]]*=//p' "$env_file" | tail -n 1)"
fi
provider="${provider%%#*}"
provider="$(printf '%s' "$provider" | tr -d " \t\r\"'" | tr '[:upper:]' '[:lower:]')"
if [ "$provider" = "ollama" ]; then
  exit 0
fi

if ! grep -qE '^GROQ_API_KEY=gsk_' "$env_file" 2>/dev/null; then
  echo ""
  echo "    Note: GROQ_API_KEY is not set in .env."
  echo "    Everything except the assistant and document extraction still works."
  echo "    Those need a key, or a local Ollama model (\"No API key?\" in the README)."
  echo "    Get a free key (no card) at https://console.groq.com/keys and add it:"
  echo "      GROQ_API_KEY=gsk_..."
  echo ""
fi
