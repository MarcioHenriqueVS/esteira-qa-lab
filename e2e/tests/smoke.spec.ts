import { expect, test } from "@playwright/test";

const shaEsperado = process.env.LAB_SHA_ESPERADO ?? "";
const senha = process.env.LAB_SENHA_SEED ?? "";
const simularFalha = process.env.LAB_SIMULAR_FALHA === "1";

test.beforeAll(() => {
  if (!shaEsperado || !senha) {
    throw new Error("LAB_SHA_ESPERADO e LAB_SENHA_SEED são obrigatórias");
  }
});

test("C6: login do operador mostra usuário, empresa, perfil e a versão da candidata", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByLabel("E-mail").fill("ana@alfa.example");
  await page.getByLabel("Senha").fill(senha);
  await page.getByRole("button", { name: "Entrar" }).click();

  await expect(page.getByTestId("usuario-nome")).toHaveText("Ana Operadora");
  await expect(page.getByTestId("usuario-perfil")).toHaveText("operador");

  const rodape = page.getByTestId("versao");
  await expect(rodape).toHaveAttribute("data-sha", shaEsperado);
  await expect(rodape).toContainText(shaEsperado.slice(0, 7));

  await page.screenshot({ path: "resultados/evidencia/inicio.png", fullPage: true });

  // Simulação de C8: uma asserção de negócio reprovada de verdade.
  await expect(page.getByTestId("empresa-nome")).toHaveText(
    simularFalha ? "Empresa que não existe" : "Kits Alfa",
  );
});
