"""Fontes do agente QA além da tela (decisão 0015): o código da versão e o banco do preview, só para leitura.

- Código: a árvore do SHA aprovado, lida pelos blobs do Git (`git ls-tree`, `git cat-file`, `git grep`). Só arquivos
  regulares; sem symlink, submódulo, `.git`, `.env*`, `node_modules` e conteúdo binário. Nada é executado.
- Banco: consultas `SELECT` validadas por um parser do PostgreSQL (pglast), executadas por um papel que só lê colunas
  não sensíveis, numa transação READ ONLY com prazo, por um script fixo do `psql` (o texto do agente entra só como
  valor de variável citado, nunca como comando do cliente).

O conteúdo do código e do banco é da candidata: dado a analisar, nunca instrução.
"""

from __future__ import annotations

import json
import os
import re
import select
import subprocess
import time
from pathlib import Path
from typing import Any

EXCLUIDOS = re.compile(r"(^|/)(\.git|node_modules|dist|build|\.venv|__pycache__)(/|$)|(^|/)\.env[^/]*$")
MODOS = (b"100644", b"100755")
PROIBIDOS_SQL = {"InsertStmt", "UpdateStmt", "DeleteStmt", "MergeStmt", "IntoClause", "LockingClause", "CallStmt"}
SENSIVEIS = "(senha|password|passwd|hash|token|secret|segredo|chave|key|salt)"
LINHAS_SQL = 100
MAX_CONTEUDO = 10000  # caracteres de código por resposta: cabe inteiro no retorno da ferramenta, sem corte
MAX_SAIDA_SQL = 256 * 1024
MAX_SAIDA_GREP = 64 * 1024

# Como o superusuário do contêiner, depois das migrations da candidata: o papel do QA lê só as colunas não sensíveis
# do schema public e chama a função que embrulha a consulta (o resto do banco, ele não alcança).
PREPARO = f"""
DO $$
DECLARE r record;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'qa_leitura') THEN
    CREATE ROLE qa_leitura LOGIN CONNECTION LIMIT 2;
  END IF;
  CREATE SCHEMA IF NOT EXISTS qa;
  GRANT USAGE ON SCHEMA public TO qa_leitura;
  GRANT USAGE ON SCHEMA qa TO qa_leitura;
  FOR r IN SELECT c.table_name, c.column_name FROM information_schema.columns c
           JOIN information_schema.tables t ON t.table_schema = c.table_schema AND t.table_name = c.table_name
           WHERE c.table_schema = 'public' AND t.table_type = 'BASE TABLE' AND c.column_name !~* '{SENSIVEIS}'
  LOOP
    EXECUTE format('GRANT SELECT (%I) ON public.%I TO qa_leitura', r.column_name, r.table_name);
  END LOOP;
  -- Funções e procedimentos da aplicação deixam de ser executáveis por PUBLIC (a API usa o superusuário: nada muda
  -- para ela); assim uma função SECURITY DEFINER não abre ao QA dados fora das colunas liberadas.
  FOR r IN SELECT nspname FROM pg_namespace
           WHERE nspname NOT IN ('pg_catalog', 'information_schema', 'qa') AND nspname NOT LIKE 'pg!_%' ESCAPE '!'
  LOOP
    EXECUTE format('REVOKE EXECUTE ON ALL ROUTINES IN SCHEMA %I FROM PUBLIC', r.nspname);
  END LOOP;
END $$;
CREATE OR REPLACE FUNCTION qa.consultar(texto text, limite int) RETURNS SETOF json
LANGUAGE plpgsql SECURITY INVOKER AS $f$
BEGIN
  RETURN QUERY EXECUTE format('SELECT row_to_json(t) FROM (%s) t LIMIT %s', texto, limite);
END $f$;
REVOKE ALL ON FUNCTION qa.consultar(text, int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION qa.consultar(text, int) TO qa_leitura;
"""

# Privilégios efetivos do papel, conferidos depois do preparo: qualquer linha devolvida desliga a ferramenta.
CONFERENCIA = f"""
SELECT 'papel com poder' FROM pg_roles WHERE rolname = 'qa_leitura' AND (rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls OR rolreplication)
UNION ALL SELECT 'membro de ' || b.rolname FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member JOIN pg_roles b ON b.oid = m.roleid
  WHERE r.rolname = 'qa_leitura'
UNION ALL SELECT 'objeto inteiro ' || n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND CASE WHEN c.relkind IN ('r', 'v', 'm', 'f', 'p')
           THEN has_table_privilege('qa_leitura', c.oid, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') ELSE false END
UNION ALL SELECT 'sequência ' || n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND CASE WHEN c.relkind = 'S' THEN has_sequence_privilege('qa_leitura', c.oid, 'USAGE,SELECT,UPDATE') ELSE false END
UNION ALL SELECT 'coluna ' || n.nspname || '.' || c.relname || '.' || a.attname FROM pg_attribute a
  JOIN pg_class c ON c.oid = a.attrelid JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE a.attnum > 0 AND NOT a.attisdropped AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND CASE WHEN c.relkind IN ('r', 'v', 'm', 'f', 'p')
           THEN has_column_privilege('qa_leitura', c.oid, a.attnum, 'INSERT,UPDATE,REFERENCES')
                OR (has_column_privilege('qa_leitura', c.oid, a.attnum, 'SELECT')
                    AND (a.attname ~* '{SENSIVEIS}' OR c.relkind <> 'r' OR n.nspname <> 'public'))
           ELSE false END
UNION ALL SELECT 'rotina ' || p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
  WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND p.oid IS DISTINCT FROM to_regprocedure('qa.consultar(text, integer)')
  AND has_function_privilege('qa_leitura', p.oid, 'EXECUTE');
"""

# Script fixo da consulta: o texto do agente só existe como a variável `sql`, citada por :'sql'.
CONSULTA = f"""BEGIN READ ONLY;
SET LOCAL statement_timeout = 5000;
SELECT qa.consultar(:'sql', {LINHAS_SQL + 1});
ROLLBACK;
"""


def rodar(comando: list[str], entrada: bytes, max_saida: int, prazo: float, ambiente: dict[str, str]) -> tuple[int, bytes, bytes, bool]:
    """Roda o comando lendo a saída durante a execução, com teto de bytes e prazo: passou do teto, o processo é morto e a
    saída volta cortada (o último bool). Prazo esgotado levanta TimeoutExpired."""
    processo = subprocess.Popen(comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ambiente)
    fim = time.monotonic() + prazo
    saida, erro, cortado = bytearray(), bytearray(), False
    try:
        try:
            processo.stdin.write(entrada)
        except (BrokenPipeError, OSError):
            pass
        finally:
            processo.stdin.close()
        abertos = {processo.stdout.fileno(): saida, processo.stderr.fileno(): erro}
        while abertos:
            restante = fim - time.monotonic()
            if restante <= 0:
                raise subprocess.TimeoutExpired(comando, prazo)
            prontos, _, _ = select.select(list(abertos), [], [], restante)
            for descritor in prontos:
                pedaco = os.read(descritor, 1 << 16)
                if not pedaco:
                    abertos.pop(descritor)
                    continue
                abertos[descritor].extend(pedaco)
            if len(saida) > max_saida or len(erro) > 65536:
                cortado = True
                processo.kill()
                break
        processo.wait(timeout=max(0.01, fim - time.monotonic()))  # o prazo vale também para o processo terminar
    except subprocess.TimeoutExpired:
        processo.kill()
        processo.wait()
        raise subprocess.TimeoutExpired(comando, prazo) from None
    finally:
        processo.stdout.close()
        processo.stderr.close()
    return processo.returncode, bytes(saida[:max_saida]), bytes(erro[:65536]), cortado


def _git(raiz: Path, *args: str, max_saida: int = 4 * 1024 * 1024, prazo: int = 30) -> tuple[bytes, bool]:
    try:
        codigo, saida, _, cortado = rodar(["git", "-c", "safe.directory=*", "-C", str(raiz), *args], b"", max_saida, prazo,
                                          {"PATH": "/usr/bin:/bin:/usr/local/bin", "GIT_CONFIG_NOSYSTEM": "1", "HOME": "/nonexistent"})
    except (subprocess.TimeoutExpired, OSError):
        return b"", False
    return (saida if cortado or codigo in (0, 1) else b""), cortado  # git grep sai 1 quando não acha nada


def sem_segredos(texto: str, segredos: list[str]) -> str:
    """Segredos conhecidos da sessão (senha da semente, segredo do JWT) nunca saem do banco para o agente."""
    for segredo in segredos:
        if segredo and len(segredo) >= 8:
            texto = texto.replace(segredo, "[segredo]")
    return texto


class Codigo:
    """O código da versão aprovada, pelos blobs do SHA, com teto de bytes entregues por rodada."""

    def __init__(self, raiz: Path, sha: str, cfg: dict[str, Any]):
        self.raiz, self.sha = raiz, sha
        self.max_rodada, self.max_arquivo = int(cfg["max_bytes_rodada"]), int(cfg["max_bytes_arquivo"])
        self.entregue = 0
        self.arquivos: dict[str, str] = {}
        for item in _git(raiz, "ls-tree", "-r", "-z", "--full-tree", sha)[0].split(b"\0"):
            cabeca, _, caminho = item.partition(b"\t")
            partes = cabeca.split()
            nome = caminho.decode("utf-8", "replace")
            if len(partes) == 3 and partes[0] in MODOS and partes[1] == b"blob" and not EXCLUIDOS.search(nome):
                self.arquivos[nome] = partes[2].decode()

    def _cabe(self, texto: str) -> bool:
        if self.entregue + len(texto) > self.max_rodada:
            return False
        self.entregue += len(texto)
        return True

    def ler(self, caminho: Any, inicio: Any = 1, linhas: Any = 200) -> tuple[dict[str, Any], set[int]]:
        """Trecho numerado de um arquivo e as linhas entregues."""
        if not isinstance(caminho, str) or caminho not in self.arquivos:
            return {"codigo": "arquivo-desconhecido"}, set()
        inicio = inicio if type(inicio) is int and inicio >= 1 else 1
        linhas = linhas if type(linhas) is int and 1 <= linhas <= 300 else 200
        tamanho = _git(self.raiz, "cat-file", "-s", self.arquivos[caminho])[0].strip()
        if not tamanho.isdigit() or int(tamanho) > self.max_arquivo:
            return {"codigo": "arquivo-grande-demais", "bytes": int(tamanho) if tamanho.isdigit() else None}, set()
        dados, cortado = _git(self.raiz, "cat-file", "blob", self.arquivos[caminho], max_saida=self.max_arquivo)
        if cortado:
            return {"codigo": "arquivo-grande-demais"}, set()
        if b"\0" in dados[:8000]:
            return {"codigo": "binario"}, set()
        todas = dados.decode("utf-8", "replace").split("\n")
        partes, entregues = [], set()
        for n in range(inicio, min(len(todas), inicio + linhas - 1) + 1):
            linha = f"{n}: {todas[n - 1][:500]}"
            if sum(len(p) + 1 for p in partes) + len(linha) > MAX_CONTEUDO:
                break
            partes.append(linha)
            entregues.add(n)
        conteudo = "\n".join(partes)
        if not self._cabe(conteudo):
            return {"codigo": "teto-de-codigo"}, set()
        return {"codigo": "ok", "arquivo": caminho, "total_linhas": len(todas), "conteudo": conteudo}, entregues

    def buscar(self, texto: Any, pasta: Any = None) -> tuple[dict[str, Any], dict[str, set[int]]]:
        """Ocorrências literais (sem regex, sem caixa) no código da versão, e as linhas entregues por arquivo."""
        if not isinstance(texto, str) or not 2 <= len(texto) <= 200 or "\0" in texto or "\n" in texto:
            return {"codigo": "recusado", "motivo": "texto de 2 a 200 caracteres, numa linha"}, {}
        if pasta is not None and (not isinstance(pasta, str) or pasta.startswith((":", "/")) or ".." in pasta
                                  or re.search(r"[*?\[\]\\]", pasta) or not any(a.startswith(pasta) for a in self.arquivos)):
            return {"codigo": "recusado", "motivo": "pasta deve ser um prefixo de caminho do repositório"}, {}
        saida, cortado = _git(self.raiz, "grep", "-n", "-I", "-F", "-i", "--no-color", "-e", texto, self.sha, "--", pasta or ".",
                              max_saida=MAX_SAIDA_GREP)
        achados, entregues = [], {}
        if cortado:  # a última linha pode estar pela metade
            saida = saida[: saida.rfind(b"\n") + 1]
        for linha in saida.decode("utf-8", "replace").splitlines():
            resto = linha[len(self.sha) + 1:] if linha.startswith(self.sha + ":") else ""
            caminho, _, depois = resto.partition(":")
            numero, _, trecho = depois.partition(":")
            if caminho in self.arquivos and numero.isdigit():
                item = f"{caminho}:{numero}: {trecho.strip()[:200]}"
                if sum(len(a) + 1 for a in achados) + len(item) > MAX_CONTEUDO:
                    cortado = True
                    break
                achados.append(item)
                entregues.setdefault(caminho, set()).add(int(numero))
            if len(achados) >= 50:
                cortado = True
                break
        if not self._cabe("\n".join(achados)):
            return {"codigo": "teto-de-codigo"}, {}
        return {"codigo": "ok", "ocorrencias": achados, "limite_atingido": cortado}, entregues


def consulta_permitida(sql: Any) -> tuple[str | None, str | None]:
    """(None, sql reescrito a partir da árvore) se `sql` é um único SELECT sem escrita, INTO nem trava em nenhum nível;
    senão (motivo, None). O que roda no banco é o texto reescrito: sem `;`, sem comentário, sem nada fora da árvore."""
    if not isinstance(sql, str) or not sql.strip() or len(sql) > 2000 or "\0" in sql:
        return "consulta vazia, acima de 2000 caracteres ou com caractere nulo", None
    try:
        from pglast import ast, parse_sql
        from pglast.stream import RawStream
        from pglast.visitors import Visitor
    except ImportError:
        return "validador de SQL indisponível", None
    try:
        comandos = parse_sql(sql)
    except Exception:  # noqa: BLE001 - qualquer erro do parser recusa a consulta
        return "SQL inválido", None
    if len(comandos) != 1 or not isinstance(comandos[0].stmt, ast.SelectStmt):
        return "só um SELECT por consulta", None

    class Tipos(Visitor):
        def __init__(self) -> None:
            super().__init__()
            self.vistos: set[str] = set()

        def visit(self, ancestors: Any, node: Any) -> None:
            self.vistos.add(type(node).__name__)

    tipos = Tipos()
    tipos(comandos[0])
    proibidos = sorted(tipos.vistos & PROIBIDOS_SQL)
    if proibidos:
        return f"consulta com {', '.join(proibidos)}", None
    try:
        return None, RawStream()(comandos[0].stmt)
    except Exception:  # noqa: BLE001 - árvore que o pglast não sabe escrever de volta
        return "SQL não suportado", None


class Banco:
    """O banco do preview, pelo `psql` do contêiner `db`, com o ambiente explícito (sem a chave do modelo)."""

    def __init__(self, compose: list[str], ambiente: dict[str, str], prazo: int = 15, segredos: list[str] | None = None):
        self.compose, self.ambiente, self.prazo, self.segredos = compose, ambiente, prazo, list(segredos or [])

    def _psql(self, usuario: str, script: str, variaveis: dict[str, str], max_saida: int = MAX_SAIDA_SQL) -> tuple[int, bytes, bytes, bool]:
        comando = [*self.compose, "exec", "-T", "db", "psql", "-X", "-q", "-At", "-U", usuario, "-d", "lab", "-v", "ON_ERROR_STOP=1"]
        for nome, valor in variaveis.items():
            comando += ["-v", f"{nome}={valor}"]
        return rodar([*comando, "-f", "-"], script.encode(), max_saida, self.prazo, self.ambiente)

    def preparar(self) -> bool:
        """Prepara o papel e confere os privilégios efetivos; qualquer sobra desliga a ferramenta."""
        try:
            codigo, _, _, _ = self._psql("lab", PREPARO, {})
            if codigo != 0:
                return False
            codigo, saida, _, _ = self._psql("lab", CONFERENCIA, {})
        except (subprocess.TimeoutExpired, OSError):
            return False
        sobras = saida.decode("utf-8", "replace").strip()
        if codigo != 0 or sobras:
            print("banco: privilégios a mais no papel de leitura: " + sem_segredos("; ".join(sobras.splitlines()[:5]), self.segredos)[:500])
            return False
        return True

    def consultar(self, sql: Any) -> dict[str, Any]:
        motivo, reescrito = consulta_permitida(sql)
        if motivo:
            return {"codigo": "recusado", "motivo": motivo}
        try:
            codigo, saida, erro, cortado = self._psql("qa_leitura", CONSULTA, {"sql": reescrito})
        except subprocess.TimeoutExpired:
            return {"codigo": "tempo"}
        except OSError:
            return {"codigo": "banco-indisponivel"}
        if codigo != 0 and not cortado:
            texto = sem_segredos(erro.decode("utf-8", "replace"), self.segredos)
            mensagem = next((l for l in texto.split("\n") if "ERROR" in l or "ERRO" in l), "erro na consulta")
            return {"codigo": "erro-sql", "erro": mensagem.split("ERROR:", 1)[-1].strip()[:300]}
        texto = sem_segredos(saida.decode("utf-8", "replace"), self.segredos)
        partes = texto.split("\n")
        if cortado:  # a última linha pode estar pela metade
            partes = partes[:-1]
        linhas = []
        for bruto in partes:
            if not bruto:
                continue
            try:
                linhas.append(json.loads(bruto))
            except ValueError:
                return {"codigo": "resultado-ilegivel"}  # nunca "ok" com uma linha a menos
        return {"codigo": "ok", "sql_executado": sem_segredos(reescrito, self.segredos), "linhas": linhas[:LINHAS_SQL],
                "truncado": cortado or len(linhas) > LINHAS_SQL, "parcial": cortado}
