# Declaração de Uso de IA

**Aluno:** Gregório Gabriel de Campos  
**RA:** 6326108  

## Ferramentas Utilizadas
- **Google Gemini** (apoio em depuração, revisão de código e estruturação de documentação).

## Como a IA Foi Utilizada
1. **Depuração e resolução de erros de ambiente:** apoio para identificar e corrigir a ausência da dependência `Pillow` (necessária para captura de screenshots no `PyAutoGUI`) e para diagnosticar a captura indevida da janela do VS Code no módulo `desktop.py`, adicionando o filtro de janelas ignoradas (`TERMOS_IGNORAR_JANELA`).
2. **Revisão de conformidade com o enunciado:** verificação de requisitos como formato do `User-Agent` dinâmico lendo `RA_ALUNO` do `.env`, respeito ao `robots.txt`, limpeza de artefatos antigos e estrutura do pacote de entrega.
3. **Estruturação de documentação:** apoio na organização e revisão textual do `README.md` e do `PDD.md` (incluindo a matriz de viabilidade e o registro de limitações conhecidas).

## Validação e Responsabilidade
Todo o código e as alterações sugeridas foram revisados, adaptados e executados localmente no ambiente da prova:
- Execução completa do fluxo (`lote`, `catalogo`, `faturas`, `erp`, `portal`, `email` e `desktop`) contra o servidor local (`sistema/servidor.py`) e o ERP Legado (`sistema/erp_desktop.py`).
- Conferência manual das saídas em `robo/saida/` (CSVs, `relatorio_faturas.xlsx` e evidências PNG) e dos registros em `sistema/registros/`.
- Validação de idempotência em reexecuções e aprovação de todos os testes automatizados via `pytest`.