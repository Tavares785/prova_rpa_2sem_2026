# Robô RPA — Contas a Pagar (ContaFácil BPO)

**Aluno:** Gregório Gabriel de Campos  
**RA:** 6326108  

Solução modular de RPA em Python para automação ponta a ponta do fluxo de Contas a Pagar da ContaFácil BPO, incluindo validação de lotes, coleta de catálogo, leitura de faturas em PDF com conversão cambial, lançamento em ERP (API e Desktop), aprovação em portal web e envio de resumo por e-mail.

---

## Pré-requisitos

- Python 3.10+
- Google Chrome instalado (para o módulo Selenium)
- Servidor de testes da prova em execução (`sistema/servidor.py`)
- ERP Legado aberto na tela para o módulo desktop (`sistema/erp_desktop.py`)

---

## Instalação e Configuração

1. Na pasta raiz do projeto, crie e ative o ambiente virtual e instale as dependências:

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r robo\requirements.txt