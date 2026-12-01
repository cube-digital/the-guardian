#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== YAML syntax =="
find . -path ./.git -prune -o \( -name '*.yml' -o -name '*.yaml' \) -print | while read -r f; do
  python3 -c "import yaml,sys; yaml.safe_load(open(sys.argv[1]))" "$f"
done

echo "== JSON syntax =="
find . -path ./.git -prune -o -name '*.json' -print | while read -r f; do
  python3 -m json.tool "$f" > /dev/null
done

if command -v actionlint >/dev/null 2>&1; then
  echo "== actionlint =="
  actionlint
else
  echo "actionlint not installed locally; skipping (CI runs it via reviewdog/action-actionlint)."
fi

if command -v yamllint >/dev/null 2>&1; then
  echo "== yamllint =="
  yamllint -d relaxed .github/workflows policies
else
  echo "yamllint not installed locally; skipping (CI installs and runs it)."
fi

echo "All checks passed."
