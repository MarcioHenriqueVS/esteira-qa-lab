export function mensagemErroLogin(status: number): string {
  if (status === 401) return "E-mail ou senha incorretos.";
  if (status === 422) return "Confira os dados informados.";
  return "Não foi possível entrar agora. Tente de novo.";
}
