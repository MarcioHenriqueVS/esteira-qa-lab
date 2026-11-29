#!/usr/bin/env bash
# Mescla um PR somente com decisão "aprovado" da execução oficial mais recente daquele
# PR e daquele SHA (decisão 0004). Recusa se a execução mais recente ainda não terminou,
# se não concluiu com sucesso, se a decisão é de outra execução ou tentativa, ou se é
# simulação. Se o PR altera arquivos de controle da esteira, exige revisão explícita:
#   esteira/bin/mesclar.sh <PR> [--controles-revisados=<sha do head>]
set -euo pipefail

pr="${1:?uso: esteira/bin/mesclar.sh <número do PR> [--controles-revisados=<sha>]}"
revisado=""
for arg in "${@:2}"; do
  case "$arg" in
    --controles-revisados=*) revisado="${arg#*=}" ;;
    *) echo "argumento desconhecido: $arg" >&2; exit 64 ;;
  esac
done
repo="${REPO:-$(gh repo view --json nameWithOwner -q .nameWithOwner)}"

sha="$(gh pr view "$pr" --repo "$repo" --json headRefOid -q .headRefOid)"
echo "PR #$pr, head $sha"

# Arquivos de controle: executam os checks obrigatórios, produzem evidência ou decidem.
controles="$(gh pr view "$pr" --repo "$repo" --json files -q '.files[].path' | grep -E \
  '^(\.github/workflows/|esteira/|e2e/|docker-compose\.yml$|app/backend/pyproject\.toml$|app/backend/tests/conftest\.py$|app/frontend/package\.json$|app/frontend/vite\.config\.ts$|app/frontend/vitest-resultado\.ts$)' \
  || true)"
if [ -n "$controles" ]; then
  echo "O PR altera arquivos de controle da esteira:"
  printf '  %s\n' $controles
  if [ "$revisado" != "$sha" ]; then
    echo "Merge recusado: exige revisão humana explícita, --controles-revisados=$sha" >&2
    exit 4
  fi
  echo "Revisão explícita dos controles registrada para $sha."
fi

# Execução oficial mais recente daquele PR e daquele SHA, inclusive as pendentes.
execucoes="$(gh run list --repo "$repo" --workflow esteira.yml --event pull_request \
  --commit "$sha" --limit 50 --json databaseId,status,conclusion,attempt,createdAt)"
selecionada=""
for id in $(echo "$execucoes" | python3 -c 'import json,sys; [print(r["databaseId"]) for r in sorted(json.load(sys.stdin), key=lambda r: r["createdAt"], reverse=True)]'); do
  prs="$(gh api "repos/$repo/actions/runs/$id" -q '[.pull_requests[].number] | map(tostring) | join(" ")')"
  if [[ " $prs " == *" $pr "* ]]; then selecionada="$id"; break; fi
done
if [ -z "$selecionada" ]; then
  echo "Merge recusado: nenhuma execução oficial do PR #$pr para $sha." >&2
  exit 2
fi

read -r status conclusao tentativa < <(gh api "repos/$repo/actions/runs/$selecionada" \
  -q '"\(.status) \(.conclusion) \(.run_attempt)"')
echo "Execução $selecionada, tentativa $tentativa: $status / $conclusao"
if [ "$status" != "completed" ]; then
  echo "Merge recusado: a execução mais recente ainda não terminou." >&2
  exit 2
fi
if [ "$conclusao" != "success" ]; then
  echo "Merge recusado: a execução mais recente não concluiu com sucesso." >&2
  exit 3
fi

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
gh run download "$selecionada" --repo "$repo" --name "decisao-$tentativa" --dir "$tmp"

python3 - "$tmp/decisao.json" "$sha" "$selecionada" "$tentativa" "$pr" <<'PY'
import json
import sys

decisao = json.load(open(sys.argv[1], encoding="utf-8"))
sha, run_id, tentativa, pr = sys.argv[2:6]
print(f"decisão: {decisao.get('resultado')} | sha: {decisao.get('sha')} | execução: "
      f"{decisao.get('run_id')}/{decisao.get('run_attempt')} | PR: {decisao.get('pr')} | "
      f"simulação: {decisao.get('simulacao')}")
problemas = []
if decisao.get("resultado") != "aprovado":
    problemas.append("decisão não é 'aprovado'")
if decisao.get("sha") != sha:
    problemas.append("decisão de outro SHA")
if str(decisao.get("run_id")) != run_id or str(decisao.get("run_attempt")) != tentativa:
    problemas.append("decisão de outra execução ou tentativa")
if str(decisao.get("pr")) != pr:
    problemas.append("decisão de outro PR")
if decisao.get("simulacao"):
    problemas.append("decisão de simulação")
if problemas:
    print("Merge recusado: " + "; ".join(problemas), file=sys.stderr)
    sys.exit(3)
PY

gh pr merge "$pr" --repo "$repo" --squash --match-head-commit "$sha" --delete-branch
