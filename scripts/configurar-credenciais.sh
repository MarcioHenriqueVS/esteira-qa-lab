#!/usr/bin/env bash
# Confere as chaves de API do laboratório e cadastra as válidas como segredos dos
# environments do GitHub (decisão 0005): as dos agentes em "agentes" e a do bot
# publicador em "publicador".
#
# Lê .env.agentes (local, ignorado pelo git, permissão 600) uma única vez, valida o
# arquivo inteiro e usa os mesmos valores até o fim. Nunca imprime nem grava valores:
# as chaves vão para os testes e para o `gh secret set` só por pipe.
#
# Uso: scripts/configurar-credenciais.sh             (confere e cadastra)
#      SEM_ENVIO=1 scripts/configurar-credenciais.sh (só confere)
set +x          # rastreio desligado antes de qualquer leitura de chave
set +a          # nada é exportado automaticamente para os subprocessos
set -euo pipefail
umask 077
# Variáveis que vão carregar chaves: limpas para não chegarem exportadas.
unset valor linha val_ANTHROPIC_API_KEY val_OPENAI_API_KEY val_LINEAR_API_KEY val_LINEAR_API_KEY_PUBLICADOR
cd "$(dirname "$0")/.."

readonly ARQUIVO=".env.agentes"
readonly REPO="github.com/MarcioHenriqueVS/esteira-qa-lab"   # host fixo, sem depender de GH_HOST
readonly AMBIENTES=(agentes publicador)
readonly NOMES=(ANTHROPIC_API_KEY OPENAI_API_KEY LINEAR_API_KEY LINEAR_API_KEY_PUBLICADOR)
readonly PADRAO_IGNORAVEL='^[[:space:]]*(#.*)?$'
readonly PADRAO_ATRIBUICAO='^[[:space:]]*(ANTHROPIC_API_KEY|OPENAI_API_KEY|LINEAR_API_KEY_PUBLICADOR|LINEAR_API_KEY)[[:space:]]*=(.*)$'

if [ ! -f "$ARQUIVO" ]; then
  echo "Arquivo $ARQUIVO não encontrado. Copie .env.agentes.example para $ARQUIVO e preencha." >&2
  exit 1
fi
chmod 600 "$ARQUIVO"

resposta="$(mktemp)"
trap 'rm -f "$resposta"' EXIT

# Normaliza um valor bruto (espaços nas pontas, aspas emparelhadas). Devolve erro se
# houver aspas desemparelhadas ou espaço dentro do valor. Roda no próprio shell.
normalizar() {
  local bruto="$1"
  bruto="${bruto#"${bruto%%[![:space:]]*}"}"
  bruto="${bruto%"${bruto##*[![:space:]]}"}"
  case "$bruto" in
    \"*\") bruto="${bruto:1:${#bruto}-2}" ;;
    \'*\') bruto="${bruto:1:${#bruto}-2}" ;;
  esac
  case "$bruto" in
    *\"* | *\'*) return 2 ;;
    *[[:space:]]*) return 3 ;;
  esac
  valor="$bruto"
}

# 1. Leitura única e validação do arquivo inteiro, antes de qualquer rede ou envio.
problemas=0
numero=0
vistos=" "
while IFS= read -r linha || [ -n "$linha" ]; do
  numero=$((numero + 1))
  linha="${linha%$'\r'}"
  if [[ "$linha" =~ $PADRAO_IGNORAVEL ]]; then
    continue
  fi
  if [[ ! "$linha" =~ $PADRAO_ATRIBUICAO ]]; then
    echo "linha $numero fora do formato (esperado: comentário, vazia ou NOME=valor de uma das chaves de .env.agentes.example)" >&2
    problemas=$((problemas + 1))
    continue
  fi
  nome="${BASH_REMATCH[1]}"
  if [[ "$vistos" == *" $nome "* ]]; then
    echo "linha $numero: $nome repetida" >&2
    problemas=$((problemas + 1))
    continue
  fi
  vistos="$vistos$nome "
  valor=""
  if normalizar "${BASH_REMATCH[2]}"; then
    printf -v "val_$nome" '%s' "$valor"
  else
    case $? in
      2) echo "linha $numero: $nome tem aspas desemparelhadas" >&2 ;;
      *) echo "linha $numero: $nome tem espaço dentro do valor" >&2 ;;
    esac
    problemas=$((problemas + 1))
  fi
done < "$ARQUIVO"
unset linha valor

# A chave dos agentes (só leitura) não pode ser a do publicador (escrita): o mesmo
# valor nos dois campos levaria a chave de escrita para o environment dos agentes.
if [ -n "${val_LINEAR_API_KEY:-}" ] && [ "${val_LINEAR_API_KEY:-}" = "${val_LINEAR_API_KEY_PUBLICADOR:-}" ]; then
  echo "LINEAR_API_KEY e LINEAR_API_KEY_PUBLICADOR têm o mesmo valor: a dos agentes precisa ser outra chave, só de leitura" >&2
  problemas=$((problemas + 1))
fi

if [ "$problemas" -gt 0 ]; then
  echo "Corrija $ARQUIVO antes de continuar: nada foi testado nem cadastrado." >&2
  exit 1
fi

# 2. Testes de autenticação: cabeçalhos pela entrada padrão (-H @-), nunca em argumento.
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

# 3. Teste e cadastro, sempre com os valores da leitura única. Cada chave vai só para
#    o seu environment: a do publicador nunca fica ao alcance dos jobs de agente.
falhas=0
for item in "ANTHROPIC_API_KEY:testar_anthropic:obrigatoria:agentes" \
            "OPENAI_API_KEY:testar_openai:obrigatoria:agentes" \
            "LINEAR_API_KEY:testar_linear:opcional:agentes" \
            "LINEAR_API_KEY_PUBLICADOR:testar_linear:opcional:publicador"; do
  IFS=: read -r nome teste tipo ambiente <<< "$item"
  variavel="val_$nome"
  if [ -z "${!variavel:-}" ]; then
    if [ "$tipo" = "obrigatoria" ]; then
      echo "✗ $nome: vazia no arquivo"
      falhas=$((falhas + 1))
    else
      echo "- $nome: vazia (opcional, ignorada)"
    fi
    continue
  fi
  codigo="$("$teste" "${!variavel}")"
  : > "$resposta"
  if [ "$codigo" != "200" ]; then
    echo "✗ $nome: autenticação recusada ($codigo); não cadastrada"
    falhas=$((falhas + 1))
    continue
  fi
  if [ "${SEM_ENVIO:-0}" = "1" ]; then
    echo "✓ $nome: autenticou (não cadastrada: SEM_ENVIO=1)"
  else
    printf '%s' "${!variavel}" | gh secret set "$nome" --env "$ambiente" --repo "$REPO" > /dev/null
    echo "✓ $nome: autenticou e foi cadastrada no environment '$ambiente'"
  fi
done
for nome in "${NOMES[@]}"; do unset "val_$nome"; done

for ambiente in "${AMBIENTES[@]}"; do
  echo
  echo "Segredos no environment '$ambiente' (só nomes e datas):"
  gh secret list --env "$ambiente" --repo "$REPO" || true
done

if [ "$falhas" -gt 0 ]; then
  echo
  echo "$falhas chave(s) com problema. Corrija em $ARQUIVO e rode de novo." >&2
  exit 1
fi
