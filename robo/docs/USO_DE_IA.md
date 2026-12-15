# Relatório de Uso de Inteligência Artificial

- **Ferramenta utilizada**: Gemini (Google)
- **Modelo**: Gemini 3.1 Pro
- **Finalidade**: Apoio na arquitetura modular, geração e refatoração dos módulos de automação RPA em Python, tratamento de exceções, retentativas e sincronização de esperas explícitas.

## Módulos e Tarefas Assistidas

1. **`robo/modules/faturas.py`**: Extração de texto estruturado em PDFs (`pdfplumber`) para layouts PT-BR e EN/bilíngue, validação de CNPJ e alçadas, deteção de duplicidades/corrompidos e consulta assíncrona paralela de cotações (`asyncio.gather` + `asyncio.to_thread`).
2. **`robo/modules/catalogo.py`**: Raspagem paginada com `requests` e `BeautifulSoup`, respeitando a restrição de rotas internas (`interno/` e `precos-custo`).
3. **`robo/modules/portal.py`**: Automação Selenium headless com esperas explícitas (`WebDriverWait`), seleção de centro de custo, troca de contexto para `iframe` (`frame-observacao`), captura de protocolo em nova aba e paginação AJAX (`#info-pagina`).
4. **`robo/modules/erp.py`**: Integração REST com autenticação Bearer, política de retentativas (`Retry` + backoff exponencial) para respostas HTTP 503 e extração do identificador `id_erp`.
5. **`robo/modules/desktop.py`**: Automação GUI (`pyautogui` com `FAILSAFE`), validação rigorosa de campos e verificação idempotente em `erp_desktop.csv`.
6. **`robo/modules/email_sender.py`**: Envio transacional de comprovativos aos fornecedores e relatório executivo em `.xlsx` via SMTP com controlo de idempotência.
7. **`robo/main.py`**: Orquestração via CLI (`config`, `lote`, `desktop`, `catalogo`, `faturas`, `portal`, `erp`, `email`, `tudo` e `--limpar-estado`), menu interativo e exportação dos relatórios finais (`relatorio_contas_a_pagar.xlsx` e `resumo_execucao.md`).
