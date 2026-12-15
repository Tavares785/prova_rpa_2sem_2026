# Robô de Contas a Pagar — ContaFacil BPO

Automação RPA end-to-end em Python para processamento de lotes CSV, raspagem de catálogo web, extração e conversão cambial de faturas PDF, aprovação em portal web, integração via API REST com ERP, lançamento em ERP desktop legado e notificações via SMTP.

## Estrutura (`robo/`)

- `config/settings.py`: Carregamento e validação de variáveis de ambiente (`.env`).
- `modules/lote.py`: Leitura, limpeza, validação de CNPJ e deduplicação dos CSVs de pagamento.
- `modules/faturas.py`: Extração de faturas PDF (`pdfplumber`), verificação de alçadas e conversão assíncrona de moedas (`USD`/`EUR` -> `BRL`).
- `modules/catalogo.py`: Raspagem web paginada do catálogo de preços (`requests` + `BeautifulSoup`).
- `modules/portal.py`: Aprovação automatizada de faturas no Portal de Fornecedores (`Selenium` + `WebDriverWait`).
- `modules/erp.py`: Lançamento de contas a pagar na API REST do ERP com retentativas e backoff exponencial.
- `modules/desktop.py`: Preenchimento automatizado no ERP Desktop legado (`PyAutoGUI` com `FAILSAFE`).
- `modules/email_sender.py`: Envio de comprovativos aos fornecedores e resumo gerencial com anexo `.xlsx` via SMTP.
- `modules/estado.py`: Persistência transacional (`estado.json`) para garantir idempotência entre execuções.
- `main.py`: Ponto de entrada CLI e menu interativo.

## Execução

- Ativar ambiente virtual: `source robo/.venv/bin/activate`
- Executar fluxo completo: `python robo/main.py tudo`
- Executar limpando estado anterior: `python robo/main.py tudo --limpar-estado`

## Saídas (`robo/saida/`)

- `relatorio_contas_a_pagar.xlsx`: Planilha consolidada (`Faturas_Aprovadas`, `Inconsistencias`, `Lote_Pagamentos`, `Catalogo_Precos`).
- `resumo_execucao.md`: Resumo executivo da execução.
- `execucao.log`: Log detalhado de todas as etapas.
