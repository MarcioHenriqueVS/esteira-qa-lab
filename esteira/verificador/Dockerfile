# Navegador do verificador (decisão 0012): a imagem oficial traz o Chromium; o pacote do
# Playwright para Python entra aqui, na mesma versão, porque o contêiner roda sem rede.
FROM mcr.microsoft.com/playwright/python:v1.65.3-noble
RUN python3 -m pip install --no-cache-dir --break-system-packages "playwright==1.65.3"
