# PDD — Processo de Contas a Pagar (ContaFacil BPO)

## 1. Matriz de viabilidade

| Etapa | Regras claras | Dados estruturados | Volume / Repetição | Estabilidade do sistema | Decisão | Justificativa |
|---|:---:|:---:|:---:|:---:|---|---|
| Processamento de lotes CSV | Alta | Média (CSV sujo normalizável) | Alto | Alta (arquivos locais) | **Automatizar** | Regras determinísticas de validação (CNPJ, alçada e Marketing) com alto ganho de precisão. |
| Lançamento no ERP Legado Desktop | Alta | Alta (`lote_resultado.csv`) | Médio/Alto | Média (UI Tkinter fixa) | **Automatizar** | Sistema sem API; PyAutoGUI elimina digitação manual repetitiva de pagamentos aprovados. |
| Raspagem do Catálogo de Preços | Alta | Alta (HTML paginado) | Médio | Alta (HTTP local + `robots.txt`) | **Automatizar** | Coleta rápida e padronizada respeitando `Crawl-delay` e caminhos permitidos. |
| Extração de Faturas PDF e Excel | Média/Alta | Média (3 leiautes + falhas) | Alto | Alta | **Automatizar com exceções** | Regex cobre os 3 leiautes conhecidos; arquivos ilegíveis ou fora do padrão vão para `pendencias` e `anomalias`. |
| Lançamentos via API REST do ERP | Alta | Alta (JSON da aba `faturas`) | Alto | Média (erros `503` simulados) | **Automatizar** | API suporta fila produtor-consumidor, retry exponencial e idempotência por código `409`. |
| Aprovação no Portal de Fornecedores | Alta | Alta (tabela JS paginada) | Médio | Média (atrasos de carregamento JS) | **Automatizar com alçada** | Valores dentro da alçada são aprovados via Selenium; valores acima seguem para humano (`AGUARDANDO_HUMANO`). |
| Envio de Resumo por E-mail | Alta | Alta (contadores e anexo `.xlsx`) | Baixo (1x por execução) | Alta (SMTP) | **Automatizar** | Consolida a visibilidade operacional para o gestor ao final do ciclo. |

---

## 2. AS-IS e TO-BE

### AS-IS (Processo manual atual)
1. O analista abre os CSVs de pagamento manualmente, corrige formatos de valor, data e CNPJ em planilha e confere limites de alçada e categoria no Excel de fornecedores.
2. Copia cada pagamento aprovado para a janela do ERP Legado Desktop campo a campo.
3. Abre os PDFs de faturas, localiza número, documento, datas e valor total, consulta a cotação cambial e consolida tudo manualmente em Excel.
4. Digita cada fatura manualmente no sistema ERP ou portal e envia e-mail ao gestor com o resumo.

### TO-BE (Processo automatizado pelo robô)
1. **Lote (`lote`):** lê `lote_01..03.csv`, normaliza campos, valida CNPJ e aplica regras de negócio gerando `lote_resultado.csv`.
2. **ERP Desktop (`desktop`):** lê os registros `APROVADO` de `lote_resultado.csv` e lança via PyAutoGUI no ERP Legado com evidências em imagem.
3. **Catálogo (`catalogo`):** valida `robots.txt`, percorre páginas do catálogo e salva `catalogo.csv`.
4. **Faturas (`faturas`):** extrai dados dos PDFs por Regex, busca cotações `USD`/`EUR` em paralelo via `asyncio`, cruza com `fornecedores.xlsx` e gera `relatorio_faturas.xlsx` (incluindo `pendencias` e `anomalias`).
5. **API ERP (`erp`):** envia as faturas em paralelo por `queue.Queue` com workers e retry exponencial para `503`, salvando `lancamentos_erp.csv`.
6. **Portal (`portal`):** extrai pendências via Selenium (`WebDriverWait`), aprova faturas dentro de `LIMITE_ALCADA` e marca as demais como `AGUARDANDO_HUMANO`.
7. **E-mail (`email`):** envia o resumo consolidado com `relatorio_faturas.xlsx` em anexo via SMTP.

---

## 3. Regras de negócio e exceções

- **Decisão autônoma do robô:**
  - Aprovação de pagamentos em lote (`APROVADO`) quando `valor > 0`, CNPJ válido e dentro de `LIMITE_ALCADA` (e `LIMITE_MARKETING` para categoria `Marketing`).
  - Lançamento no ERP desktop e via API REST para faturas válidas.
  - Aprovação no portal de faturas com `valor <= LIMITE_ALCADA`.
- **Encaminhamento para revisão humana (exceções):**
  - `ERRO_CRITICO` e `NAO_PROCESSADO`: valor inválido ou `<= 0` interrompe o lote corrente (`break`).
  - `REJEITADO_CADASTRO`: CNPJ inválido no lote.
  - `AUDITORIA`: valor acima de `LIMITE_ALCADA` ou fornecedor `Marketing` acima de `LIMITE_MARKETING`.
  - `AGUARDANDO_HUMANO`: fatura no portal acima de `LIMITE_ALCADA`.
  - Aba `pendencias` (`ARQUIVO_ILEGIVEL`, `CAMPO_AUSENTE:<campo>`, `FORNECEDOR_NAO_CADASTRADO`) e aba `anomalias` (`NUMERO_DUPLICADO`, `VENCIMENTO_ANTES_EMISSAO`, `VALOR_ACIMA_ALCADA`) no relatório de faturas.

---

## 4. Sistemas, credenciais e entradas/saídas

| Etapa | Sistema / Fonte | Credencial (`.env`) | Entradas | Saídas |
|---|---|---|---|---|
| `lote` | Arquivos locais | `LIMITE_ALCADA`, `LIMITE_MARKETING` | `dados/lotes/*.csv`, `dados/fornecedores.xlsx` | `robo/saida/lote_resultado.csv` |
| `desktop` | ERP Legado (Tkinter) | N/A | `robo/saida/lote_resultado.csv` | Registros no ERP + `robo/saida/evidencias/*.png` |
| `catalogo` | Catálogo Web (`:8000`) | `URL_CATAL`, `RA` | `/robots.txt`, `/catalogo/` | `robo/saida/catalogo.csv` |
| `faturas` | PDFs + API Cotação (`:8000`) | `cota` | `dados/faturas/*.pdf`, `dados/fornecedores.xlsx` | `robo/saida/relatorio_faturas.xlsx` |
| `erp` | API REST ERP (`:8000`) | `lacamento`, `TOKEN_API` | `relatorio_faturas.xlsx` (aba `faturas`) | `robo/saida/lancamentos_erp.csv` |
| `portal` | Portal Web (`:8000`) | `LOGIN`, `CONTAS_ROBO`, `PORTAL_SENHA`, `RA` | Faturas pendentes no portal | `portal_pendencias.csv`, `portal_aprovacoes.csv` |
| `email` | SMTP (`:1025`) | `HOST`, `PORTA_SMTP`, `TSL`, `EMAIL_*` | Arquivos de saída + `relatorio_faturas.xlsx` | E-mail enviado ao gestor |

---

## 5. Controles, riscos e retomada

- **Limite de alçada:** `LIMITE_ALCADA` (padrão `10000.00`) e `LIMITE_MARKETING` (padrão `5000.00`) são definidos pela gestão financeira via variáveis de ambiente (`.env`), nunca fixados no código.
- **Segregação de funções:** o mesmo robô que lança faturas na API do ERP também aprova faturas dentro da alçada no portal. Esse acúmulo aumenta o risco de fraude ou erro em cadeia caso uma regra/parâmetro seja adulterado. **Recomendação:** manter aprovação final acima da alçada estritamente humana, exigir dupla aprovação ou credenciais distintas entre lançamento e aprovação e auditar periodicamente os protocolos gerados e logs rotativos.
- **Duplicidade entre execuções e interrupções:** cada item concluído em `erp` e `portal` é gravado imediatamente em `robo/estado/estado.json`. Em reexecuções ou retomada após `Ctrl+C`/queda de rede, o robô consulta `estado.json` para não reenviar lançamentos já feitos (`JA_LANCADO`, `tentativas=0`) nem reaplicar aprovações no portal.
- **Divergência entre `estado.json` e o sistema-alvo:** se `estado.json` registrar um item como concluído, mas o sistema-alvo tiver sido resetado (`servidor.py --reset`) ou perdido o registro, o robô pulará o item acreditando que já foi processado. Nesse cenário, o operador deve executar `python main.py tudo --limpar-estado` para descartar o estado local obsoleto e reprocessar em sincronia com o sistema (contando com a resposta `409` da API para eventuais itens que de fato já existam no servidor).
