# PDD - Documento de Definição do Processo

## 1. Identificação

**Projeto:** ContaFacilBot
**Processo:** Automação de Contas a Pagar
**RA:** 6326207
**Responsável:** Ana Clara Santos de Souza

## 2. Objetivo

Automatizar atividades do processo de contas a pagar, reduzindo tarefas manuais, erros de preenchimento e retrabalho, além de melhorar o controle dos pagamentos.

## 3. Escopo

A automação contempla:

- Leitura e validação de lotes de pagamentos em CSV.
- Consulta e geração de catálogo.
- Extração de informações de faturas em PDF.
- Conversão de moedas e identificação de anomalias.
- Envio de lançamentos para a API do ERP.
- Aprovação de faturas no portal.
- Preenchimento de pagamentos no ERP Desktop.
- Geração e envio de relatórios por e-mail.

## 4. Entradas

- Arquivos CSV com dados dos pagamentos.
- Planilha de fornecedores.
- Arquivos PDF de faturas.
- Variáveis de ambiente e credenciais.
- Dados retornados pela API, portal e sistema desktop.

## 5. Fluxo do processo

1. Carregar as configurações.
2. Ler os arquivos de entrada.
3. Validar CNPJ, valores e datas.
4. Classificar os pagamentos conforme as regras de negócio.
5. Consultar o catálogo e processar as faturas.
6. Gerar relatórios e identificar pendências.
7. Enviar os lançamentos ao ERP.
8. Processar aprovações no portal.
9. Executar a automação desktop separadamente.
10. Consolidar os resultados e enviar o relatório por e-mail.

## 6. Regras de negócio

- CNPJ deve possuir 14 dígitos e dígitos verificadores válidos.
- Valores devem ser numéricos, finitos e positivos.
- Datas devem seguir formatos aceitos pelo sistema.
- Pagamentos acima do limite de alçada são encaminhados para auditoria.
- Pagamentos de marketing acima do limite específico também são encaminhados para auditoria.
- Faturas duplicadas ou com inconsistências são registradas como anomalias.
- Lançamentos já existentes no ERP não devem ser enviados novamente.

## 7. Tratamento de exceções

O robô registra erros em logs e relatórios. Falhas de comunicação podem gerar novas tentativas. Registros inválidos são identificados e separados para análise, evitando que sejam processados como pagamentos aprovados.

## 8. Saídas

- Relatórios CSV.
- Planilha consolidada de faturas.
- Relatórios de pendências e anomalias.
- Registros de lançamentos no ERP.
- Logs de execução.
- Evidências da automação desktop.
- Relatórios enviados por e-mail.

## 9. Benefícios esperados

Redução do trabalho manual, padronização das validações, rastreabilidade dos lançamentos, identificação antecipada de inconsistências e maior confiabilidade no processo de contas a pagar.
