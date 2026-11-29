import { type FormEvent, useEffect, useState } from "react";

import { carregarMe, entrar, ErroApi, type Me } from "./api";
import { mensagemErroLogin } from "./sessao";
import { BUILD_SHA, shaCurto } from "./versao";

const CHAVE_TOKEN = "lab.token";

function lerToken(): string | null {
  try {
    return sessionStorage.getItem(CHAVE_TOKEN);
  } catch {
    return null;
  }
}

function gravarToken(token: string | null): void {
  try {
    if (token) sessionStorage.setItem(CHAVE_TOKEN, token);
    else sessionStorage.removeItem(CHAVE_TOKEN);
  } catch {
    // Sem armazenamento: a sessão vale só enquanto a página estiver aberta.
  }
}

function Login({ aoEntrar }: { aoEntrar: (token: string) => void }) {
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  async function enviar(evento: FormEvent) {
    evento.preventDefault();
    setErro(null);
    setEnviando(true);
    try {
      aoEntrar(await entrar(email, senha));
    } catch (falha) {
      setErro(mensagemErroLogin(falha instanceof ErroApi ? falha.status : 0));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <form className="cartao" onSubmit={enviar}>
      <h1>Entrar</h1>
      <label>
        E-mail
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
      </label>
      <label>
        Senha
        <input
          type="password"
          value={senha}
          onChange={(e) => setSenha(e.target.value)}
          required
        />
      </label>
      {erro && <p role="alert">{erro}</p>}
      <button type="submit" disabled={enviando}>
        Entrar
      </button>
    </form>
  );
}

function Inicio({ me, aoSair }: { me: Me; aoSair: () => void }) {
  return (
    <section className="cartao">
      <h1>Início</h1>
      <dl>
        <dt>Usuário</dt>
        <dd data-testid="usuario-nome">{me.usuario.nome}</dd>
        <dt>Empresa</dt>
        <dd data-testid="empresa-nome">{me.empresa.nome}</dd>
        <dt>Perfil</dt>
        <dd data-testid="usuario-perfil">{me.usuario.perfil}</dd>
      </dl>
      <button type="button" onClick={aoSair}>
        Sair
      </button>
    </section>
  );
}

export function App() {
  const [token, setToken] = useState<string | null>(lerToken);
  const [me, setMe] = useState<Me | null>(null);

  useEffect(() => {
    if (!token) {
      setMe(null);
      return;
    }
    let ativo = true;
    carregarMe(token)
      .then((dados) => ativo && setMe(dados))
      .catch(() => {
        if (!ativo) return;
        gravarToken(null);
        setToken(null);
      });
    return () => {
      ativo = false;
    };
  }, [token]);

  function aoEntrar(novo: string) {
    gravarToken(novo);
    setToken(novo);
  }

  function aoSair() {
    gravarToken(null);
    setToken(null);
  }

  return (
    <div className="pagina">
      <main>
        {!token && <Login aoEntrar={aoEntrar} />}
        {token && !me && <p>Carregando…</p>}
        {token && me && <Inicio me={me} aoSair={aoSair} />}
      </main>
      <footer data-testid="versao" data-sha={BUILD_SHA}>
        Versão {shaCurto(BUILD_SHA)}
      </footer>
    </div>
  );
}
