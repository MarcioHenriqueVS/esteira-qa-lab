export type Me = {
  usuario: { id: number; nome: string; email: string; perfil: string };
  empresa: { id: number; nome: string };
};

export class ErroApi extends Error {
  constructor(public readonly status: number) {
    super(`HTTP ${status}`);
  }
}

export async function entrar(email: string, senha: string): Promise<string> {
  const resposta = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, senha }),
  });
  if (!resposta.ok) throw new ErroApi(resposta.status);
  const corpo = (await resposta.json()) as { token: string };
  return corpo.token;
}

export async function carregarMe(token: string): Promise<Me> {
  const resposta = await fetch("/api/me", { headers: { Authorization: `Bearer ${token}` } });
  if (!resposta.ok) throw new ErroApi(resposta.status);
  return (await resposta.json()) as Me;
}
