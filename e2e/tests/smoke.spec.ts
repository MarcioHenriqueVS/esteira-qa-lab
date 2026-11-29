import { expect, test } from "@playwright/test";

const shaEsperado = process.env.LAB_SHA_ESPERADO ?? "";
const senha = process.env.LAB_SENHA_SEED ?? "";
const simularFalha = process.env.LAB_SIMULAR_FALHA === "1";

type Afirmacao = { id: string; ok: boolean; matcher: string | null };

// Registra cada afirmação de forma estruturada. Uma falha só conta como reprovação
// quando o matcher chegou a avaliar e não passou (matcherResult presente); erro de
// navegador ou de página fechada chega sem matcherResult e fica inconclusivo.
async function afirmar(registro: Afirmacao[], id: string, verificar: () => Promise<void>) {
  try {
    await verificar();
    registro.push({ id, ok: true, matcher: null });
  } catch (erro) {
    const matcher = (erro as { matcherResult?: { name?: string } }).matcherResult?.name ?? null;
    registro.push({ id, ok: false, matcher });
    throw erro;
  }
}

test.beforeAll(() => {
  if (!shaEsperado || !senha) {
    throw new Error("LAB_SHA_ESPERADO e LAB_SENHA_SEED são obrigatórias");
  }
});

test("C6: login do operador mostra usuário, empresa, perfil e a versão da candidata", async ({
  page,
}, info) => {
  const registro: Afirmacao[] = [];
  try {
    await page.goto("/");
    await page.getByLabel("E-mail").fill("ana@alfa.example");
    await page.getByLabel("Senha").fill(senha);
    await page.getByRole("button", { name: "Entrar" }).click();

    await afirmar(registro, "usuario", () =>
      expect(page.getByTestId("usuario-nome")).toHaveText("Ana Operadora"),
    );
    await afirmar(registro, "perfil", () =>
      expect(page.getByTestId("usuario-perfil")).toHaveText("operador"),
    );
    const rodape = page.getByTestId("versao");
    await afirmar(registro, "sha-completo", () =>
      expect(rodape).toHaveAttribute("data-sha", shaEsperado),
    );
    await afirmar(registro, "sha-curto", () => expect(rodape).toContainText(shaEsperado.slice(0, 7)));

    await page.screenshot({ path: "resultados/evidencia/inicio.png", fullPage: true });

    // Simulação de C8: uma asserção de negócio reprovada de verdade.
    await afirmar(registro, "empresa", () =>
      expect(page.getByTestId("empresa-nome")).toHaveText(
        simularFalha ? "Empresa que não existe" : "Kits Alfa",
      ),
    );
  } finally {
    await info.attach("afirmacoes", {
      body: JSON.stringify(registro),
      contentType: "application/json",
    });
  }
});
