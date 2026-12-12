# PDD — Process Definition Document
## Automação de Contas a Pagar — ContaFácil BPO

**Responsável:** Gregório Gabriel de Campos  
**RA:** 6326108  
**Versão:** 1.0  

---

## 1. Visão Geral e Objetivo

Automatizar ponta a ponta o fluxo operacional de **Contas a Pagar** da ContaFácil BPO, reduzindo erros manuais de digitação, tempo de processamento de lotes e faturas, e garantindo rastreabilidade por meio de logs, evidências e controle de idempotência.

### Escopo
- **Dentro do escopo:** validação de lotes CSV, coleta de catálogo web, extração de faturas PDF com conversão cambial, lançamento em ERP via API REST, aprovação em portal web via Selenium, lançamento no ERP Legado Desktop via PyAutoGUI e envio de relatório por e-mail.
- **Fora do escopo:** aprovação manual de faturas acima do limite de alçada (`AGUARDANDO_HUMANO`), correção manual de PDFs corrompidos/digitalizados e tomada de decisão sobre erros críticos de lote.

---

## 2. Descrição do Processo (AS-IS vs. TO-BE)

### Processo Atual (AS-IS)
Um analista financeiro recebe arquivos de lotes (`.csv`) e faturas (`.pdf`), consulta fornecedores em planilha (`.xlsx`), verifica preços no catálogo web, consulta cotações de moedas estrangeiras, lança manualmente os pagamentos no ERP (API/Desktop), aprova faturas no portal web interno e consolida um relatório em Excel para envio por e-mail ao gestor. O processo é repetitivo, sujeito a falhas humanas e lento em volumes maiores.

### Processo Automatizado (TO-BE)
1. **Validação de Lotes (`lote`):** lê `lote_01.csv` a `lote_03.csv`, cruza com `fornecedores.xlsx`, aplica regras de alçada e de Marketing e gera `lote_resultado.csv`.
2. **Coleta de Catálogo (`catalogo`):** navega pelas páginas do catálogo respeitando `robots.txt` (`can_fetch` e `crawl_delay`) e gera `catalogo.csv`.
3. **Leitura de Faturas (`faturas`):** extrai campos via Regex dos PDFs, consulta cotações USD/EUR em paralelo, registra anomalias (como PDFs corrompidos) e gera `relatorio_faturas.xlsx`.
4. **Lançamento via API (`erp`):** enfileira faturas válidas com `queue.Queue` e 3 workers concorrentes, tratando `503` com retry/backoff exponencial e `409` como já lançado, gerando `lancamentos_erp.csv`.
5. **Aprovação no Portal (`portal`):** faz login via Selenium, extrai faturas paginadas, aprova itens dentro da alçada (com `Select`, `iframe`, `confirm` e captura de protocolo em nova aba) e separa pendências acima da alçada em `portal_pendencias.csv`.
6. **Lançamento no ERP Legado (`desktop`):** ativa a janela `ERP Legado - Contas a Pagar`, lança os pagamentos aprovados via `PyAutoGUI`, captura evidências antes/depois e gera `desktop_resultado.csv`.
7. **Notificação (`email`):** envia e-mail de resumo com anexo via SMTP ao gestor.

---

## 3. Regras de Negócio e Tratamento de Exceções

| Tipo | Cenário | Ação do Robô |
|---|---|---|
| **Negócio** | Pagamento com `ERRO_CRITICO` no lote | Interrompe imediatamente o lote atual (`break`) e marca itens restantes como `NAO_PROCESSADO`. |
| **Negócio** | Regra de Marketing / Limite de alçada | Reprova ou encaminha para `AGUARDANDO_HUMANO` conforme `LIMITE_MARKETING` e `LIMITE_ALCADA` do `.env`. |
| **Negócio** | Fatura em USD ou EUR | Converte para BRL utilizando a cotação obtida na API de cotações. |
| **Técnica** | PDF corrompido ou ilegível | Captura a exceção, registra na aba `anomalias` do Excel e segue para o próximo arquivo. |
| **Técnica** | Instabilidade da API (`503` / timeout) | Executa retentativa com backoff exponencial até `MAX_RETRIES`. |
| **Técnica** | Reexecução após falha | Consulta `estado/estado.json` para pular itens já lançados/aprovados (idempotência). |
| **Técnica** | Janela de erro ou ERP Desktop fechado | Registra erro no log, salva screenshot (quando aplicável) e interrompe com mensagem clara. |

---

## 4. Matriz de Viabilidade de Automação

Avaliação de cada etapa do processo segundo critérios de RPA (**1 = Baixo** a **5 = Alto**):

| Etapa do Processo | Baseado em Regras | Dados Estruturados | Volume / Repetitividade | Estabilidade do Sistema | Viabilidade RPA | Decisão |
|---|:---:|:---:|:---:|:---:|:---:|---|
| **Validação de Lotes CSV** | 5 | 5 | 5 | 5 | **Alta** | Automatizar (Python / CSV) |
| **Coleta de Catálogo Web** | 5 | 4 | 4 | 4 | **Alta** | Automatizar (HTTP + BS4 + `robots.txt`) |
| **Extração de Faturas PDF + Câmbio** | 4 | 3 | 5 | 4 | **Alta** | Automatizar (Regex + exceção para PDFs corrompidos) |
| **Lançamento no ERP via API** | 5 | 5 | 5 | 4 | **Alta** | Automatizar (API REST + fila + retry/backoff) |
| **Aprovação no Portal Web** | 4 | 4 | 4 | 4 | **Alta** | Automatizar (Selenium; acima da alçada vai para humano) |
| **Lançamento no ERP Legado Desktop** | 5 | 4 | 4 | 2 | **Média** | Automatizar com cautela (PyAutoGUI + evidências + `FAILSAFE`) |
| **Envio de Relatório por E-mail** | 5 | 5 | 5 | 5 | **Alta** | Automatizar (SMTP com anexo) |

### Conclusão da Viabilidade
O processo é **altamente viável para RPA**, pois possui regras claras, entradas majoritariamente estruturadas e alta repetitividade. O único ponto de atenção é o **ERP Legado Desktop**, cuja estabilidade de interface é menor por depender de foco de janela e navegação por teclado; por isso, foi mitigado com `FAILSAFE`, filtro de janelas, idempotência e evidências visuais.

---

## 5. Sistemas, Entradas e Saídas

- **Entradas:** `dados/fornecedores.xlsx`, `dados/lotes/*.csv`, `dados/faturas/*.pdf`, variáveis de ambiente (`robo/.env`).
- **Sistemas:** Servidor web/API local (`sistema/servidor.py`), Portal Web, API de Cotações, API do ERP, ERP Legado Desktop (`sistema/erp_desktop.py`) e servidor SMTP.
- **Saídas (`robo/saida/`):** `lote_resultado.csv`, `catalogo.csv`, `relatorio_faturas.xlsx`, `lancamentos_erp.csv`, `portal_aprovacoes.csv`, `portal_pendencias.csv`, `desktop_resultado.csv`, `evidencias/*.png` e `logs/robo.log` (não versionado no Git).