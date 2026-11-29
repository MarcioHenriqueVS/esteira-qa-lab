#!/usr/bin/env bash
# Mescla um PR somente com decisão "aprovado" de execução oficial (pull_request,
# não simulação) para o SHA atual do head (decisão 0004). Novo push exige nova aprovação.
set -euo pipefail

pr="${1:?uso: esteira/bin/mesclar.sh <número do PR>}"
repo="${REPO:-$(gh repo view --json nameWithOwner -q .nameWithOwner)}"

sha="$(gh pr view "$pr" --repo "$repo" --json headRefOid -q .headRefOid)"
run_id="$(gh run list --repo "$repo" --workflow esteira.yml --event pull_request \
  --commit "$sha" --status completed --json databaseId -q '.[0].databaseId')"
if [ -z "$run_id" ]; then
  echo "Sem execução oficial concluída para $sha. Nada foi mesclado." >&2
  exit 2
fi

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
gh run download "$run_id" --repo "$repo" --name decisao --dir "$tmp"

python3 - "$tmp/decisao.json" "$sha" <<'PY'
import json
import sys

decisao = json.load(open(sys.argv[1], encoding="utf-8"))
sha = sys.argv[2]
print(f"decisão: {decisao.get('resultado')} | sha: {decisao.get('sha')} "
      f"| simulação: {decisao.get('simulacao')}")
aprovado = (decisao.get("resultado") == "aprovado" and decisao.get("sha") == sha
            and not decisao.get("simulacao"))
if not aprovado:
    print("Merge recusado: precisa de decisão 'aprovado', oficial, para o SHA atual.",
          file=sys.stderr)
sys.exit(0 if aprovado else 3)
PY

gh pr merge "$pr" --repo "$repo" --squash --match-head-commit "$sha" --delete-branch
