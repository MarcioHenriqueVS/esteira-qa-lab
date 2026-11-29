#!/usr/bin/env bash
# Confere as chaves de API do laboratório e cadastra as válidas como segredos do
# environment "agentes" no GitHub (decisão 0005).
#
# Lê .env.agentes (local, ignorado pelo git, permissão 600). Nunca imprime nem grava
# valores: as chaves vão para os testes e para o `gh secret set` só por pipe.
#
# Uso: scripts/configurar-credenciais.sh             (confere e cadastra)
#      SEM_ENVIO=1 scripts/configurar-credenciais.sh (só confere)
set +x          # rastreio desligado antes de qualquer leitura de chave
set +a          # nada é exportado automaticamente para os subprocessos
set -euo pipefail
umask 077
unset valor     # garante que a variável da chave não chegue exportada
cd "$(dirname "$0")/.."

readonly ARQUIVO=".env.agentes"
readonly REPO="github.com/MarcioHenriqueVS/esteira-qa-lab"   # host fixo, sem depender de GH_HOST
readonly AMBIENTE="agentes"
readonly NOMES=(ANTHROPIC_API_KEY OPENAI_API_KEY LINEAR_API_KEY)
readonly PADRAO_LINHA='^[[:space:]]*(#.*)?$|^[[:space:]]*(ANTHROPIC_API_KEY|OPENAI_API_KEY|LINEAR_API_KEY)[[:space:]]*='

if [ ! -f "$ARQUIVO" ]; then
  echo "Arquivo $ARQUIVO não encontrado. Copie .env.agentes.example para $ARQUIVO e preencha." >&2
  exit 1
fi
chmod 600 "$ARQUIVO"

resposta="$(mktemp)"
trap 'rm -f "$resposta"' EXIT

# Lê o valor de uma variável sem executar o arquivo. Retorna erro (código 2) se a
# linha estiver duplicada, com aspas desemparelhadas ou com espaço dentro do valor.
ler() {
  local nome="$1" linhas valor
  linhas="$(grep -cE "^[[:space:]]*${nome}[[:space:]]*=" "$ARQUIVO" || true)"
  if [ "$linhas" -gt 1 ]; then
    echo "$nome aparece $linhas vezes" >&2
    return 2
  fi
  valor="$(sed -n "s/^[[:space:]]*${nome}[[:space:]]*=//p" "$ARQUIVO" | tr -d '\r')"
  valor="${valor#"${valor%%[![:space:]]*}"}"
  valor="${valor%"${valor##*[![:space:]]}"}"
  case "$valor" in
    \"*\") valor="${valor:1:${#valor}-2}" ;;
    \'*\') valor="${valor:1:${#valor}-2}" ;;
  esac
  case "$valor" in
    *\"* | *\'*) echo "$nome tem aspas desemparelhadas" >&2; return 2 ;;
    *[[:space:]]*) echo "$nome tem espaço dentro do valor" >&2; return 2 ;;
  esac
  printf '%s' "$valor"
}

# Testes de autenticação: cabeçalhos pela entrada padrão (-H @-), nunca em argumento.
testar_anthropic() {
  printf 'x-api-key: %s\nanthropic-version: 2023-06-01\n' "$1" |
    curl -q -sS -o "$resposta" -w '%{http_code}' --max-time 20 -H @- \
      https://api.anthropic.com/v1/models || echo "000"
}

testar_openai() {
  printf 'Authorization: Bearer %s\n' "$1" |
    curl -q -sS -o "$resposta" -w '%{http_code}' --max-time 20 -H @- \
      https://api.openai.com/v1/models || echo "000"
}

testar_linear() {
  local codigo
  codigo="$(printf 'Authorization: %s\nContent-Type: application/json\n' "$1" |
    curl -q -sS -o "$resposta" -w '%{http_code}' --max-time 20 -H @- \
      --data '{"query":"{ viewer { id } }"}' https://api.linear.app/graphql || echo "000")"
  if [ "$codigo" != "200" ]; then
    echo "$codigo"
    return
  fi
  # 200 só conta com data.viewer.id preenchido e sem erros GraphQL.
  if python3 - "$resposta" <<'PY'
import json, sys
try:
    corpo = json.load(open(sys.argv[1], encoding="utf-8"))
except ValueError:
    sys.exit(1)
if not isinstance(corpo, dict) or corpo.get("errors"):
    sys.exit(1)
dados = corpo.get("data")
viewer = dados.get("viewer") if isinstance(dados, dict) else None
ident = viewer.get("id") if isinstance(viewer, dict) else None
sys.exit(0 if isinstance(ident, str) and ident else 1)
PY
  then
    echo "200"
  else
    echo "200-sem-viewer"
  fi
}

# 1. Validação de todas as linhas antes de qualquer rede ou envio: só linhas vazias,
#    comentários e atribuições às três chaves previstas.
problemas=0
numero=0
while IFS= read -r linha || [ -n "$linha" ]; do
  numero=$((numero + 1))
  if ! printf '%s\n' "${linha%$'\r'}" | grep -qE "$PADRAO_LINHA"; then
    echo "linha $numero fora do formato (esperado: comentário, vazia ou NOME=valor de uma das três chaves)" >&2
    problemas=$((problemas + 1))
  fi
done < "$ARQUIVO"
for nome in "${NOMES[@]}"; do
  if ! ler "$nome" > /dev/null; then
    problemas=$((problemas + 1))
  fi
done
if [ "$problemas" -gt 0 ]; then
  echo "Corrija $ARQUIVO antes de continuar: nada foi testado nem cadastrado." >&2
  exit 1
fi

# 2. Teste de autenticação e cadastro.
falhas=0
for item in "ANTHROPIC_API_KEY:testar_anthropic:obrigatoria" \
            "OPENAI_API_KEY:testar_openai:obrigatoria" \
            "LINEAR_API_KEY:testar_linear:opcional"; do
  IFS=: read -r nome teste tipo <<< "$item"
  valor="$(ler "$nome")"
  if [ -z "$valor" ]; then
    if [ "$tipo" = "obrigatoria" ]; then
      echo "✗ $nome: vazia no arquivo"
      falhas=$((falhas + 1))
    else
      echo "- $nome: vazia (opcional, ignorada)"
    fi
    continue
  fi
  codigo="$("$teste" "$valor")"
  : > "$resposta"
  if [ "$codigo" != "200" ]; then
    echo "✗ $nome: autenticação recusada ($codigo); não cadastrada"
    falhas=$((falhas + 1))
    continue
  fi
  if [ "${SEM_ENVIO:-0}" = "1" ]; then
    echo "✓ $nome: autenticou (não cadastrada: SEM_ENVIO=1)"
  else
    printf '%s' "$valor" | gh secret set "$nome" --env "$AMBIENTE" --repo "$REPO" > /dev/null
    echo "✓ $nome: autenticou e foi cadastrada no environment '$AMBIENTE'"
  fi
done
unset valor

echo
echo "Segredos no environment '$AMBIENTE' (só nomes e datas):"
gh secret list --env "$AMBIENTE" --repo "$REPO" || true

if [ "$falhas" -gt 0 ]; then
  echo
  echo "$falhas chave(s) com problema. Corrija em $ARQUIVO e rode de novo." >&2
  exit 1
fi
