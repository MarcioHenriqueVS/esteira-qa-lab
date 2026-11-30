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

read -r sha destino < <(gh pr view "$pr" --repo "$repo" --json headRefOid,baseRefName \
  -q '"\(.headRefOid) \(.baseRefName)"') || {
  echo "Merge recusado: não foi possível consultar o PR." >&2; exit 5; }
if [ "$destino" != "main" ]; then
  echo "Merge recusado: o destino do PR é '$destino', não 'main'." >&2
  exit 8
fi
echo "PR #$pr, head $sha"

# Lista completa de arquivos do PR, consultada à parte: falha ou lista incompleta recusa.
arquivos_json="$(gh pr view "$pr" --repo "$repo" --json files,changedFiles)" || {
  echo "Merge recusado: não foi possível consultar os arquivos do PR." >&2; exit 5; }
arquivos="$(echo "$arquivos_json" | python3 -c '
import json, sys
dados = json.load(sys.stdin)
caminhos = [f["path"] for f in dados.get("files") or []]
if not caminhos or len(caminhos) != dados.get("changedFiles"):
    sys.exit(1)
print("\n".join(caminhos))
')" || { echo "Merge recusado: lista de arquivos do PR vazia ou incompleta." >&2; exit 5; }

# Arquivos de controle: executam os checks obrigatórios, produzem evidência ou decidem.
padrao='^(\.github/workflows/|esteira/|e2e/|docker-compose\.yml$|app/backend/pyproject\.toml$|app/backend/tests/conftest\.py$|app/frontend/package\.json$|app/frontend/vite\.config\.ts$|app/frontend/vitest-resultado\.ts$)'
controles="$(printf '%s\n' "$arquivos" | grep -E "$padrao" || true)"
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

base_usada="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("base_sha") or "")' "$tmp/decisao.json")"
if [ -z "$base_usada" ]; then
  echo "Merge recusado: a decisão não registra a base usada." >&2
  exit 3
fi

# Os controles da main atual precisam ser os mesmos da base usada na decisão.
# Pasta ausente nos dois commits conta como igual; presente em só um, ou commit que não
# pode ser consultado, recusa. Se mudaram, é preciso uma execução nova do PR sobre a base
# atual (repetir a execução antiga preserva a base antiga).
git fetch --quiet origin main
main_atual="$(git rev-parse --verify "origin/main^{commit}")" || {
  echo "Merge recusado: não foi possível consultar a main." >&2; exit 6; }
git cat-file -e "$base_usada^{commit}" 2>/dev/null || git fetch --quiet origin "$base_usada" || {
  echo "Merge recusado: não foi possível consultar a base usada ($base_usada)." >&2; exit 6; }
for pasta in esteira .github/workflows; do
  arvore_base="$(git rev-parse --verify --quiet "$base_usada:$pasta" || echo ausente)"
  arvore_main="$(git rev-parse --verify --quiet "$main_atual:$pasta" || echo ausente)"
  if [ "$arvore_base" != "$arvore_main" ]; then
    echo "Merge recusado: os controles em '$pasta' mudaram na main desde a base usada" \
         "($base_usada → $main_atual). Rode uma execução nova do PR sobre a base atual." >&2
    exit 7
  fi
done
echo "Controles da main iguais aos da base usada ($base_usada)."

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
