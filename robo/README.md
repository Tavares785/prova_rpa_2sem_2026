# ContaFacilBot - Automação de Contas a Pagar

Projeto desenvolvido para a Prova Final de RPA.

## Objetivo

Automatizar etapas do processo de contas a pagar, incluindo validação de lotes, consulta de catálogo, leitura de faturas, integração com ERP, portal, sistema desktop e envio de relatórios por e-mail.

## Estrutura

- config/: configurações.
- dados/: arquivos de entrada.
- docs/: documentação.
- estado/: controle dos itens processados.
- modules/: módulos de automação.
- saida/: relatórios, logs e evidências.
- tests/: testes automatizados.
- main.py: ponto de entrada.
- requirements.txt: dependências.

## Instalação

Requisitos: Python 3.10 ou superior.

Na pasta robo:

    python -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt

Configure as variáveis de ambiente usando .env.example como referência. Não compartilhe credenciais nem o arquivo .env.

## Execução

Dentro da pasta robo:

    python main.py

Comandos disponíveis:

    python main.py config
    python main.py lote
    python main.py catalogo
    python main.py faturas
    python main.py erp
    python main.py portal
    python main.py email
    python main.py desktop
    python main.py tudo

O comando tudo executa lotes, catálogo, faturas, ERP, portal e e-mail. A automação desktop é executada separadamente.

## Módulos principais

- validacoes.py: valida CNPJ, valores e datas.
- lotes.py: processa e classifica pagamentos.
- catalogo.py: consulta e gera catálogo.
- faturas.py: lê PDFs, converte moedas e gera relatórios.
- erp.py: integra com a API do ERP e controla lançamentos.
- portal.py: automatiza o portal.
- desktop.py e desktop_windows.py: automatizam o sistema desktop.
- email.py: prepara e envia relatórios.
- controle.py: mantém o estado dos itens processados.

## Saídas

Os resultados são armazenados em saida/, incluindo relatórios CSV, planilhas, logs e evidências.

## Testes

Execute:

    python -m pytest tests/ -v

## Decisões técnicas

O projeto utiliza módulos separados por responsabilidade, variáveis de ambiente para configurações, validações antes das operações, tratamento de exceções, logs e persistência de estado para reduzir o risco de lançamentos duplicados.
