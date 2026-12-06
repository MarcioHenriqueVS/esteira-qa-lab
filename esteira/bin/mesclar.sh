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

# Arquivos de controle: executam os checks obrigatórios, produzem evidência, decidem ou definem
# quem decide. A mesma lista do .github/CODEOWNERS (decisão 0013; test_regras.py confere).
padrao='^(\.github/|esteira/|e2e/|docs/guias/|docker-compose\.yml$|app/backend/pyproject\.toml$|app/backend/uv\.lock$|app/backend/tests/conftest\.py$|app/frontend/package\.json$|app/frontend/package-lock\.json$|app/frontend/vite\.config\.ts$|app/frontend/vitest-resultado\.ts$)'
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
# Qualquer consulta que falhe aborta: nunca se cai para uma execução anterior por falta de resposta.
execucao_oficial() {
  local execucoes ids id prs
  execucoes="$(gh run list --repo "$repo" --workflow esteira.yml --event pull_request \
    --commit "$sha" --limit 50 --json databaseId,status,conclusion,attempt,createdAt)" || return 1
  ids="$(echo "$execucoes" | python3 -c 'import json,sys; [print(r["databaseId"]) for r in sorted(json.load(sys.stdin), key=lambda r: r["createdAt"], reverse=True)]')" || return 1
  for id in $ids; do
    prs="$(gh api "repos/$repo/actions/runs/$id" -q '[.pull_requests[].number] | map(tostring) | join(" ")')" || return 1
    if [[ " $prs " == *" $pr "* ]]; then echo "$id"; return 0; fi
  done
}
selecionada="$(execucao_oficial)" || {
  echo "Merge recusado: não foi possível consultar as execuções da esteira." >&2; exit 9; }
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

# Check do aceite do PR (decisão 0009), no modo que a política vigente na main define.
# A política é lida com um parser de TOML; modo ausente ou inválido recusa o merge.
# "observacao": mostra o último status, sem bloquear. "obrigatorio": dispara o validador
# agora (o card pode ter mudado depois do último verde), espera exatamente essa execução e
# exige o resultado aprovado para este PR, este SHA e esta execução da esteira.
py_toml=""
for candidato in python3 python3.13 python3.12 python3.11; do
  if command -v "$candidato" >/dev/null 2>&1 && "$candidato" -c 'import tomllib' 2>/dev/null; then
    py_toml="$candidato"; break
  fi
done
if [ -z "$py_toml" ]; then
  echo "Merge recusado: é preciso Python 3.11 ou mais novo para ler a política." >&2; exit 9
fi
leitura="$(git show "$main_atual:esteira/politicas/avanco.toml" | "$py_toml" -c '
import sys, tomllib
politica = tomllib.loads(sys.stdin.read())
aceite = politica.get("aceite")
modo = aceite.get("modo") if isinstance(aceite, dict) else None
versao = politica.get("versao")
if modo not in ("observacao", "obrigatorio") or not isinstance(versao, str) or not versao or " " in versao:
    sys.exit(1)
print(modo, versao)')" || {
  echo "Merge recusado: a política vigente na main não define o modo do check do aceite, ou ele é inválido." >&2; exit 9; }
read -r modo_aceite versao_politica <<< "$leitura"

if [ "$modo_aceite" = "observacao" ]; then
  ultimo="$(gh api "repos/$repo/commits/$sha/statuses" \
    -q '[.[] | select(.context == "aceite")][0] | "\(.state): \(.description)"' 2>/dev/null || true)"
  echo "Aceite do PR em observação (não bloqueia): ${ultimo:-sem status para este SHA}"
else
  pedido="merge-$pr-$(date +%s)-$RANDOM"
  corpo="$("$py_toml" -c '
import json, sys
pr, execucao, tentativa, sha, pedido = sys.argv[1:6]
print(json.dumps({"ref": "main", "return_run_details": True,
                  "inputs": {"pr": pr, "execucao": execucao, "tentativa": tentativa, "sha": sha, "pedido": pedido}}))
' "$pr" "$selecionada" "$tentativa" "$sha" "$pedido")"
  # A API devolve o ID da execução criada; se não devolver, a execução é achada pelo pedido, que é único.
  resposta="$(printf '%s' "$corpo" | gh api -X POST "repos/$repo/actions/workflows/aceite-do-pr.yml/dispatches" --input - 2>/dev/null)" || {
    gh workflow run aceite-do-pr.yml --repo "$repo" --ref main \
      -f pr="$pr" -f execucao="$selecionada" -f tentativa="$tentativa" -f sha="$sha" -f pedido="$pedido" >/dev/null || {
      echo "Merge recusado: não foi possível disparar o check do aceite." >&2; exit 9; }
    resposta=""
  }
  validador="$(printf '%s' "$resposta" | "$py_toml" -c '
import json, sys
try:
    numero = json.loads(sys.stdin.read() or "null").get("workflow_run_id")
except (ValueError, AttributeError):
    numero = None
print(numero if isinstance(numero, int) else "")')"
  for _ in $(seq 1 30); do
    [ -n "$validador" ] && break
    sleep 4
    validador="$(gh run list --repo "$repo" --workflow aceite-do-pr.yml --event workflow_dispatch --limit 30 \
      --json databaseId,displayTitle -q ".[] | select(.displayTitle | endswith(\" $pedido\")) | .databaseId" | head -1)"
  done
  if [ -z "$validador" ]; then
    echo "Merge recusado: a execução do check do aceite não apareceu." >&2; exit 9
  fi
  gh run watch "$validador" --repo "$repo" >/dev/null 2>&1 || true
  dados_do_validador="$(gh api "repos/$repo/actions/runs/$validador" \
    -q '"\(.status) \(.conclusion) \(.run_attempt) \(.head_sha)"')" || {
    echo "Merge recusado: não foi possível consultar a execução do check do aceite." >&2; exit 9; }
  read -r v_status v_conclusao v_tentativa v_sha <<< "$dados_do_validador"
  if [ "$v_status" != "completed" ] || [ "$v_conclusao" != "success" ]; then
    echo "Merge recusado: o check do aceite terminou como $v_status / $v_conclusao (execução $validador)." >&2; exit 9
  fi
  if [ "$v_sha" != "$main_atual" ]; then
    echo "Merge recusado: o check do aceite rodou com outra versão da main ($v_sha)." >&2; exit 9
  fi
  gh run download "$validador" --repo "$repo" --name "aceite-$v_tentativa" --dir "$tmp/aceite" || {
    echo "Merge recusado: o check do aceite não publicou o resultado." >&2; exit 9; }
  python3 - "$tmp/aceite/aceite.json" "$pr" "$sha" "$selecionada" "$tentativa" "$pedido" "$validador" "$v_tentativa" \
    "$main_atual" "$versao_politica" <<'PYACEITE'
import json
import sys

aceite = json.load(open(sys.argv[1], encoding="utf-8"))
pr, sha, execucao, tentativa, pedido, validador, v_tentativa, main, politica = sys.argv[2:11]
esteira = aceite.get("esteira") or {}
quem = aceite.get("validador") or {}
print(f"aceite: {aceite.get('resultado')} | card: {aceite.get('card')} | contrato: {str(aceite.get('contrato'))[:12]} "
      f"versão {aceite.get('versao_contrato')} | motivos: {'; '.join(aceite.get('motivos') or []) or 'nenhum'}")
problemas = []
if aceite.get("resultado") != "aprovado":
    problemas.append("o aceite do PR não está aprovado")
if str(aceite.get("pr")) != pr or aceite.get("sha") != sha:
    problemas.append("resultado de outro PR ou de outro SHA")
if str(esteira.get("execucao")) != execucao or str(esteira.get("tentativa")) != tentativa:
    problemas.append("resultado de outra execução ou tentativa da esteira")
if (aceite.get("pedido") != pedido or str(quem.get("execucao")) != validador
        or str(quem.get("tentativa")) != v_tentativa or quem.get("sha") != main):
    problemas.append("resultado de outro pedido, de outra tentativa do validador ou de outra versão da main")
if aceite.get("politica_versao") != politica or aceite.get("modo") != "obrigatorio":
    problemas.append("resultado de outra versão da política")
if problemas:
    print("Merge recusado: " + "; ".join(problemas), file=sys.stderr)
    sys.exit(9)
PYACEITE
  # O validador pode concluir com sucesso sem publicar (identidade que mudou no caminho):
  # o último status `aceite` do SHA tem de ser de sucesso e apontar para esta execução e tentativa.
  status_publicado="$(gh api "repos/$repo/commits/$sha/statuses?per_page=100" \
    -q '[.[] | select(.context == "aceite")][0] | "\(.state) \(.target_url)"')" || {
    echo "Merge recusado: não foi possível consultar o status do aceite." >&2; exit 9; }
  if [ "$status_publicado" != "success https://github.com/$repo/actions/runs/$validador/attempts/$v_tentativa" ]; then
    echo "Merge recusado: o status aceite do SHA não é o desta conferência ($status_publicado)." >&2; exit 9
  fi
fi

# Imediatamente antes do merge: o PR, a main e a execução oficial têm de continuar os mesmos.
git fetch --quiet origin main
if [ "$(gh pr view "$pr" --repo "$repo" --json headRefOid -q .headRefOid)" != "$sha" ] \
   || [ "$(git rev-parse --verify "origin/main^{commit}")" != "$main_atual" ]; then
  echo "Merge recusado: o PR ou a main mudaram durante a conferência." >&2; exit 9
fi
estado_agora="$(gh api "repos/$repo/actions/runs/$selecionada" -q '"\(.status) \(.run_attempt)"')" || {
  echo "Merge recusado: não foi possível reconsultar a execução da esteira." >&2; exit 9; }
oficial_agora="$(execucao_oficial)" || {
  echo "Merge recusado: não foi possível reconsultar as execuções da esteira." >&2; exit 9; }
if [ "$oficial_agora" != "$selecionada" ] || [ "$estado_agora" != "completed $tentativa" ]; then
  echo "Merge recusado: há execução ou tentativa mais nova da esteira para este PR." >&2; exit 9
fi

gh pr merge "$pr" --repo "$repo" --squash --match-head-commit "$sha" --delete-branch
