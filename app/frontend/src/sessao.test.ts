import { describe, expect, it } from "vitest";

import { mensagemErroLogin } from "./sessao";
import { shaCurto } from "./versao";

describe("mensagemErroLogin", () => {
  it("não diferencia senha errada de usuário inexistente", () => {
    expect(mensagemErroLogin(401)).toBe("E-mail ou senha incorretos.");
  });

  it("orienta a conferir os dados em erro de validação", () => {
    expect(mensagemErroLogin(422)).toBe("Confira os dados informados.");
  });

  it("usa mensagem genérica para falhas inesperadas", () => {
    expect(mensagemErroLogin(500)).toBe("Não foi possível entrar agora. Tente de novo.");
    expect(mensagemErroLogin(0)).toBe("Não foi possível entrar agora. Tente de novo.");
  });
});

describe("shaCurto", () => {
  it("mostra os 7 primeiros caracteres", () => {
    expect(shaCurto("0123456789abcdef")).toBe("0123456");
  });
});
