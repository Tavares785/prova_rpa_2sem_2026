# Robô de Contas a Pagar — ContaFacil BPO

Automação ponta a ponta do fluxo de Contas a Pagar da ContaFacil BPO, estruturada em módulos independentes orquestrados por `main.py`.

## Arquitetura

### Diagrama de módulos e fluxo

```mermaid
flowchart TD
    Main["main.py (CLI / Menu Interativo)"] --> Config["config/settings.py (.env tipado)"]
    Main --> Logger["modules/logger.py (RotatingFileHandler)"]
    Main --> Pipeline["modules/pipeline.py (comando tudo)"]
    Main --> Desktop["modules/desktop.py (PyAutoGUI - ERP Legado)"]

    Pipeline --> Lote["modules/lote.py (lote_resultado.csv)"]
    Pipeline --> Catalogo["modules/catalogo.py (catalogo.csv)"]
    Pipeline --> Faturas["modules/faturas.py (relatorio_faturas.xlsx)"]
    Pipeline --> ERP["modules/erp_api.py (lancamentos_erp.csv)"]
    Pipeline --> Portal["modules/portal.py (portal_pendencias.csv / portal_aprovacoes.csv)"]
    Pipeline --> Email["modules/email_sender.py (SMTP + anexo)"]

    ERP --> Estado["modules/estado.py (estado/estado.json)"]
    Portal --> Estado
```

### Estrutura de pastas

```text
robo/
├── main.py                  # CLI e menu interativo (while True)
├── config/                  # Carregamento tipado do .env e mascaramento de segredos
├── modules/                 # Um módulo por responsabilidade
│   ├── logger.py            # Log rotativo (1 MB, 3 backups) + máscara LGPD
│   ├── estado.py            # Persistência atômica de retomada/idempotência
│   ├── lote.py              # Regras e validação de lotes (Aulas 02, 04)
│   ├── desktop.py           # Automação do ERP Legado (Aulas 06, 07)
│   ├── portal.py            # Portal de Fornecedores via Selenium (Aulas 08, 09)
│   ├── catalogo.py          # Raspagem de catálogo com robots.txt (Aula 10)
│   ├── faturas.py           # Extração PDF + Regex + Excel + cotações async (Aulas 11, 13)
│   ├── erp_api.py           # Fila produtor-consumidor + retry backoff (Aulas 12, 13)
│   ├── email_sender.py      # Envio de resumo com anexo via SMTP (Aula 12)
│   └── pipeline.py          # Orquestração sequencial do comando tudo
├── saida/                   # Arquivos CSV/XLSX, evidências e logs gerados
├── estado/                  # estado.json (ignorado no Git)
├── docs/
│   ├── PDD.md               # Process Definition Document (Aula 05)
│   └── USO_DE_IA.md         # Registro de uso de IA
├── tests/                   # Testes automatizados com pytest
├── .env.example             # Nomes das variáveis de ambiente (sem valores reais)
├── .gitignore               # Ignora .venv/, .env, estado/, __pycache__/, logs
└── requirements.txt         # Dependências com versão fixada
```

## Instalação

```bash
cd robo
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Configuração (`.env`)

1. Copie `.env.example` para `.env`:
   ```bash
   cp .env.example .env
   ```
2. Preencha as credenciais, URLs e o seu `RA` em `robo/.env`.
3. Valide o carregamento tipado e o mascaramento de segredos com:
   ```bash
   python main.py config
   ```

## Execução

```bash
cd robo
python main.py                        # menu interativo
python main.py config                 # exibe configurações tipadas e mascaradas
python main.py lote                   # processa lotes de pagamento
python main.py desktop                # lança pagamentos aprovados no ERP desktop
python main.py catalogo               # raspa catálogo de preços
python main.py faturas                # lê PDFs e gera relatório Excel
python main.py erp                    # envia faturas à API do ERP
python main.py portal                 # extrai pendências e aprova faturas no portal
python main.py email                  # envia resumo por e-mail com anexo
python main.py tudo                   # executa lote -> catalogo -> faturas -> erp -> portal -> email
python main.py tudo --limpar-estado   # limpa estado/estado.json antes de executar tudo
```

## Decisões e limitações

1. **Carregamento explícito de booleanos e tipos em `config/settings.py`:**
   - *Alternativa descartada:* usar `os.getenv(...)` espalhado pelos módulos e `bool(valor)`.
   - *Motivo:* em Python, `bool("false")` retorna `True`. Centralizar a conversão em uma `dataclass(frozen=True)` garante tipos exatos (`str`, `int`, `float`, `bool`) e evita falhas silenciosas em flags como `MODO_PRODUCAO` e `TSL`.
2. **Persistência atômica em `estado/estado.json` via arquivo temporário (`.tmp` + `replace`):**
   - *Alternativa descartada:* gravar diretamente em `estado.json` apenas ao final da execução.
   - *Motivo:* se o processo for interrompido por `Ctrl+C` ou falha de rede no meio da gravação, uma escrita direta pode corromper o JSON. A substituição atômica por item concluído preserva a retomada segura.
3. **Uso de `openpyxl` puro em vez de `pandas` para planilhas Excel:**
   - *Alternativa descartada:* adicionar `pandas` como dependência obrigatória.
   - *Motivo:* `openpyxl` já atende à leitura de `dados/fornecedores.xlsx` e geração controlada das 4 abas de `relatorio_faturas.xlsx` com menor sobrecarga de instalação no Python 3.14.

### Limitações conhecidas (em evolução)
- **Módulos de domínio em construção:** nesta etapa inicial de estruturação (`Passo 2`), os comandos `lote`, `desktop`, `catalogo`, `faturas`, `erp`, `portal`, `email` e `tudo` retornam código de saída `1` indicando implementação pendente até a conclusão de cada aula.
- **Dependência de estado local versus estado do sistema:** `estado/estado.json` registra apenas o que este robô concluiu localmente; caso os sistemas-alvo sejam resetados (`servidor.py --reset`) sem `--limpar-estado`, há risco de divergência até a reexecução limpa.
