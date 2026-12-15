import sys
from pathlib import Path
from typing import Any

import pandas as pd

from config.settings import carregar_config, exibir_config
from modules.catalogo import raspar_catalogo
from modules.desktop import processar_erp_desktop
from modules.email_sender import enviar_comprovantes_fornecedores, enviar_resumo_financeiro
from robo.modules.erp_legado import lancar_faturas_erp
from modules.estado import GerenciadorEstado
from modules.faturas import processar_faturas
from modules.logger import configurar_logger
from modules.lote import processar_lotes
from modules.portal import aprovar_faturas_portal


def _gerar_relatorios_finais(
    cfg,
    lote_valido: list[dict[str, Any]],
    faturas_validas: list[dict[str, Any]],
    faturas_rejeitadas: list[dict[str, Any]],
    lancamentos_erp: list[dict[str, Any]],
    catalogo: list[dict[str, Any]],
    logger,
) -> Path:
    xlsx_path = cfg.DIR_SAIDA / "relatorio_contas_a_pagar.xlsx"
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        pd.DataFrame(lancamentos_erp or faturas_validas).to_excel(writer, sheet_name="Faturas_Aprovadas", index=False)
        pd.DataFrame(faturas_rejeitadas).to_excel(writer, sheet_name="Inconsistencias", index=False)
        pd.DataFrame(lote_valido).to_excel(writer, sheet_name="Lote_Pagamentos", index=False)
        pd.DataFrame(catalogo).to_excel(writer, sheet_name="Catalogo_Precos", index=False)

    md_path = cfg.DIR_SAIDA / "resumo_execucao.md"
    total_brl = sum(float(item.get("valor_brl", 0.0)) for item in lancamentos_erp)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("# Resumo de Execucao - Contas a Pagar (ContaFacil BPO)\n\n")
        f.write(f"- **Registros validos no lote CSV**: {len(lote_valido)}\n")
        f.write(f"- **Faturas PDF validas extraidas**: {len(faturas_validas)}\n")
        f.write(f"- **Faturas PDF com erro/inconsistencia**: {len(faturas_rejeitadas)}\n")
        f.write(f"- **Lancamentos processados no ERP**: {len(lancamentos_erp)}\n")
        f.write(f"- **Valor total consolidado (BRL)**: R$ {total_brl:,.2f}\n")
        f.write(f"- **Itens extraidos do catalogo web**: {len(catalogo)}\n")

    logger.info(f"Relatorios finais gerados: {xlsx_path} e {md_path}")
    return xlsx_path


def executar_comando(comando: str, limpar_estado: bool = False) -> int:
    cfg = carregar_config()
    cfg.DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    logger = configurar_logger(cfg.DIR_SAIDA)
    estado = GerenciadorEstado(cfg.DIR_ESTADO)

    if limpar_estado:
        estado.limpar()
        logger.info("Estado anterior removido (--limpar-estado).")

    try:
        if comando == "config":
            exibir_config(cfg)
            return 0
        if comando == "lote":
            processar_lotes(cfg, logger)
            return 0
        if comando == "desktop":
            lote = processar_lotes(cfg, logger)
            processar_erp_desktop(lote, cfg, estado, logger)
            return 0
        if comando == "catalogo":
            raspar_catalogo(cfg, logger)
            return 0
        if comando == "faturas":
            processar_faturas(cfg, logger)
            return 0
        if comando == "portal":
            faturas_validas, _ = processar_faturas(cfg, logger)
            aprovar_faturas_portal(faturas_validas, cfg, estado, logger)
            return 0
        if comando == "erp":
            faturas_validas, _ = processar_faturas(cfg, logger)
            aprovadas = aprovar_faturas_portal(faturas_validas, cfg, estado, logger)
            lancar_faturas_erp(aprovadas, cfg, estado, logger)
            return 0
        if comando == "email":
            faturas_validas, _ = processar_faturas(cfg, logger)
            aprovadas = aprovar_faturas_portal(faturas_validas, cfg, estado, logger)
            lancados = lancar_faturas_erp(aprovadas, cfg, estado, logger)
            enviar_comprovantes_fornecedores(lancados, cfg, estado, logger)
            return 0
        if comando == "tudo":
            lote_valido = processar_lotes(cfg, logger)
            catalogo = raspar_catalogo(cfg, logger)
            faturas_validas, faturas_rejeitadas = processar_faturas(cfg, logger)
            aprovadas = aprovar_faturas_portal(faturas_validas, cfg, estado, logger)
            lancamentos_erp = lancar_faturas_erp(aprovadas, cfg, estado, logger)
            processar_erp_desktop(lote_valido, cfg, estado, logger)

            xlsx_path = _gerar_relatorios_finais(
                cfg, lote_valido, faturas_validas, faturas_rejeitadas, lancamentos_erp, catalogo, logger
            )
            enviar_comprovantes_fornecedores(lancamentos_erp, cfg, estado, logger)
            total_ok = sum(1 for x in lancamentos_erp if x.get("status_erp") in ("LANCADO", "JA_LANCADO"))
            enviar_resumo_financeiro(xlsx_path, len(faturas_validas), total_ok, cfg, logger)
            logger.info("=== Execucao completa ('tudo') concluida com sucesso ===")
            return 0

        logger.error(f"Comando desconhecido: {comando}")
        return 1
    except Exception as exc:
        logger.exception(f"Erro durante execucao do comando '{comando}': {exc}")
        return 1


def menu_interativo() -> int:
    opcoes = {
        "1": "config",
        "2": "lote",
        "3": "desktop",
        "4": "catalogo",
        "5": "faturas",
        "6": "erp",
        "7": "portal",
        "8": "email",
        "9": "tudo",
    }
    while True:
        print("\n=== CONTAFACIL BPO - ROBO CONTAS A PAGAR ===")
        for k, v in opcoes.items():
            print(f"{k} - {v}")
        print("0 - Sair")
        escolha = input("Escolha uma opcao: ").strip()
        if escolha == "0":
            return 0
        if escolha not in opcoes:
            print("Opcao invalida.")
            continue
        executar_comando(opcoes[escolha])


def main() -> int:
    args = sys.argv[1:]
    if not args:
        return menu_interativo()
    return executar_comando(args[0].lower(), limpar_estado="--limpar-estado" in args[1:])


if __name__ == "__main__":
    raise SystemExit(main())
