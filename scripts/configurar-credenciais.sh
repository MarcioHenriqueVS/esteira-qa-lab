#!/usr/bin/env bash
# Confere as chaves de API do laboratório e cadastra as válidas como segredos do
# environment "agentes" no GitHub (decisão 0005).
#
# Lê .env.agentes (local, ignorado pelo git). Nunca imprime valores: as chaves vão
# para os testes por arquivo de cabeçalho temporário (fora da linha de comando) e
# para o GitHub pela entrada padrão do `gh secret set`.
#
# Uso: scripts/configurar-credenciais.sh
#      ARQUIVO=outro.env scripts/configurar-credenciais.sh   (outro arquivo de chaves)
#      SEM_ENVIO=1 scripts/configurar-credenciais.sh         (só confere, não cadastra)
set -euo pipefail
cd "$(dirname "$0")/.."

arquivo="${ARQUIVO:-.env.agentes}"
repo="${REPO:-MarcioHenriqueVS/esteira-qa-lab}"
ambiente="agentes"

if [ ! -f "$arquivo" ]; then
  echo "Arquivo $arquivo não encontrado. Copie .env.agentes.example para $arquivo e preencha." >&2
  exit 1
fi
chmod 600 "$arquivo"

tmp="$(mktemp -d)"
chmod 700 "$tmp"
trap 'rm -rf "$tmp"' EXIT

# Lê o valor de uma variável do arquivo sem executá-lo (sem `source`).
ler() {
  local valor
  valor="$(sed -n "s/^[[:space:]]*$1[[:space:]]*=//p" "$arquivo" | tail -n 1 | tr -d '\r')"
  valor="${valor#"${valor%%[![:space:]]*}"}"   # tira espaços à esquerda
  valor="${valor%"${valor##*[![:space:]]}"}"   # tira espaços à direita
  valor="${valor#\"}"; valor="${valor%\"}"
  valor="${valor#\'}"; valor="${valor%\'}"
  printf '%s' "$valor"
}

# Faz a requisição de teste com os cabeçalhos em arquivo e devolve o código HTTP.
requisitar() {
  local url="$1" metodo="$2" corpo="${3:-}"
  if [ -n "$corpo" ]; then
    curl -sS -o "$tmp/resposta" -w '%{http_code}' --max-time 20 -X "$metodo" \
      -H @"$tmp/cabecalhos" --data "$corpo" "$url" || echo "000"
  else
    curl -sS -o "$tmp/resposta" -w '%{http_code}' --max-time 20 -X "$metodo" \
      -H @"$tmp/cabecalhos" "$url" || echo "000"
  fi
}

testar_anthropic() {
  printf 'x-api-key: %s\nanthropic-version: 2023-06-01\n' "$1" > "$tmp/cabecalhos"
  requisitar https://api.anthropic.com/v1/models GET
}

testar_openai() {
  printf 'Authorization: Bearer %s\n' "$1" > "$tmp/cabecalhos"
  requisitar https://api.openai.com/v1/models GET
}

testar_linear() {
  printf 'Authorization: %s\nContent-Type: application/json\n' "$1" > "$tmp/cabecalhos"
  local codigo
  codigo="$(requisitar https://api.linear.app/graphql POST '{"query":"{ viewer { id } }"}')"
  # O GraphQL do Linear pode responder 200 com erros no corpo.
  if [ "$codigo" = "200" ] && grep -q '"errors"' "$tmp/resposta"; then
    echo "200-com-erro"
  else
    echo "$codigo"
  fi
}

cadastrar() {
  local nome="$1" valor="$2"
  printf '%s' "$valor" > "$tmp/valor"
  gh secret set "$nome" --env "$ambiente" --repo "$repo" < "$tmp/valor" > /dev/null
  rm -f "$tmp/valor"
}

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
  rm -f "$tmp/cabecalhos" "$tmp/resposta"
  if [ "$codigo" != "200" ]; then
    echo "✗ $nome: o fornecedor recusou (HTTP $codigo); não cadastrada"
    falhas=$((falhas + 1))
    continue
  fi
  if [ "${SEM_ENVIO:-0}" = "1" ]; then
    echo "✓ $nome: válida (não cadastrada: SEM_ENVIO=1)"
  else
    cadastrar "$nome" "$valor"
    echo "✓ $nome: válida e cadastrada no environment '$ambiente'"
  fi
done
unset valor

echo
echo "Segredos no environment '$ambiente' (só nomes e datas):"
gh secret list --env "$ambiente" --repo "$repo" || true

if [ "$falhas" -gt 0 ]; then
  echo
  echo "$falhas chave(s) com problema. Corrija em $arquivo e rode de novo." >&2
  exit 1
fi
