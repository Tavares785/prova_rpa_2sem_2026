"""Módulo de envio do resumo por e-mail via SMTP (Aula 12)."""

from __future__ import annotations

import csv
import logging
import smtplib
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Callable

import openpyxl

from config.settings import Settings
from modules.logger import mask_email

ASSUNTO_PREFIXO = "[RPA ContaFacil] Resumo da execucao"


def _contar_por_coluna(csv_path: Path, coluna: str, logger: logging.Logger) -> tuple[int, dict[str, int]]:
    """Conta total de linhas e ocorrências por valor de uma coluna em um CSV."""
    if not csv_path.exists():
        logger.warning("Arquivo de saída ausente para resumo de e-mail: %s", csv_path.name)
        return 0, {}

    contagem: dict[str, int] = {}
    total = 0
    with open(csv_path, mode="r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            total += 1
            chave = (row.get(coluna) or "").strip() or "DESCONHECIDO"
            contagem[chave] = contagem.get(chave, 0) + 1
    return total, contagem


def _contar_abas_excel(xlsx_path: Path, logger: logging.Logger) -> dict[str, int]:
    """Conta registros (excluindo cabeçalho) nas abas de relatorio_faturas.xlsx."""
    contagens = {"faturas": 0, "pendencias": 0, "anomalias": 0}
    if not xlsx_path.exists():
        logger.warning("Planilha ausente para resumo de e-mail: %s", xlsx_path.name)
        return contagens

    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        for aba in contagens:
            if aba in wb.sheetnames:
                ws = wb[aba]
                rows = ws.iter_rows(values_only=True)
                next(rows, None)  # pula cabeçalho
                contagens[aba] = sum(1 for row in rows if any(cell is not None for cell in row))
    finally:
        wb.close()
    return contagens


def coletar_resumo_execucao(saida_dir: Path, logger: logging.Logger) -> dict[str, Any]:
    """Agrega contadores de todas as etapas a partir dos arquivos em robo/saida/."""
    total_pagamentos, pagamentos_por_status = _contar_por_coluna(
        saida_dir / "lote_resultado.csv",
        "status",
        logger,
    )
    faturas_abas = _contar_abas_excel(saida_dir / "relatorio_faturas.xlsx", logger)
    total_erp, erp_por_status = _contar_por_coluna(
        saida_dir / "lancamentos_erp.csv",
        "status",
        logger,
    )
    total_portal, portal_por_status = _contar_por_coluna(
        saida_dir / "portal_aprovacoes.csv",
        "status",
        logger,
    )
    total_catalogo, catalogo_promo = _contar_por_coluna(
        saida_dir / "catalogo.csv",
        "em_promocao",
        logger,
    )

    return {
        "total_pagamentos": total_pagamentos,
        "pagamentos_por_status": pagamentos_por_status,
        "faturas_validas": faturas_abas["faturas"],
        "faturas_pendencias": faturas_abas["pendencias"],
        "faturas_anomalias": faturas_abas["anomalias"],
        "total_erp": total_erp,
        "erp_por_status": erp_por_status,
        "total_portal": total_portal,
        "portal_por_status": portal_por_status,
        "total_catalogo": total_catalogo,
        "catalogo_promocao": catalogo_promo.get("sim", 0),
    }


def _formatar_mapa(mapa: dict[str, int]) -> str:
    if not mapa:
        return "  - nenhum registro"
    return "\n".join(f"  - {k}: {v}" for k, v in sorted(mapa.items()))


def montar_mensagem_email(
    settings: Settings,
    resumo: dict[str, Any],
    anexo_path: Path,
) -> EmailMessage:
    """Constrói o objeto EmailMessage com resumo no corpo e relatorio_faturas.xlsx anexado."""
    if not anexo_path.exists():
        raise FileNotFoundError(
            f"Anexo obrigatório não encontrado: {anexo_path}. Execute 'faturas' antes."
        )

    msg = EmailMessage()
    msg["From"] = settings.EMAIL_REMETENTE
    msg["To"] = settings.EMAIL_DESTINATARIO
    msg["Subject"] = f"{ASSUNTO_PREFIXO} - {settings.BOT_NAME}"

    corpo = (
        f"Resumo da execução do robô ContaFacil BPO ({settings.BOT_NAME} | RA {settings.RA})\n"
        "\n"
        f"1. Pagamentos em lote (total: {resumo['total_pagamentos']}):\n"
        f"{_formatar_mapa(resumo['pagamentos_por_status'])}\n"
        "\n"
        "2. Faturas PDF e Excel:\n"
        f"  - faturas válidas processadas: {resumo['faturas_validas']}\n"
        f"  - faturas pendentes: {resumo['faturas_pendencias']}\n"
        f"  - anomalias detectadas: {resumo['faturas_anomalias']}\n"
        "\n"
        f"3. Lançamentos na API do ERP (total: {resumo['total_erp']}):\n"
        f"{_formatar_mapa(resumo['erp_por_status'])}\n"
        "\n"
        f"4. Aprovações no Portal de Fornecedores (total: {resumo['total_portal']}):\n"
        f"{_formatar_mapa(resumo['portal_por_status'])}\n"
        "\n"
        "5. Catálogo de preços:\n"
        f"  - produtos coletados: {resumo['total_catalogo']}\n"
        f"  - em promoção: {resumo['catalogo_promocao']}\n"
        "\n"
        "Segue em anexo o arquivo relatorio_faturas.xlsx.\n"
    )
    msg.set_content(corpo, subtype="plain", charset="utf-8")

    dados_anexo = anexo_path.read_bytes()
    msg.add_attachment(
        dados_anexo,
        maintype="application",
        subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=anexo_path.name,
    )
    return msg


def enviar_email_resumo(
    settings: Settings,
    logger: logging.Logger,
    *,
    smtp_factory: Callable[..., Any] = smtplib.SMTP,
) -> dict[str, Any]:
    """Coleta contadores, monta a mensagem e envia via SMTP."""
    anexo_path = settings.SAIDA_DIR / "relatorio_faturas.xlsx"
    resumo = coletar_resumo_execucao(settings.SAIDA_DIR, logger)
    msg = montar_mensagem_email(settings, resumo, anexo_path)

    with smtp_factory(settings.HOST, settings.PORTA_SMTP, timeout=settings.TIMEOUT_SEGUNDOS) as smtp:
        if settings.TSL:
            smtp.starttls()
        if settings.SMTP_SENHA:
            smtp.login(settings.SMTP_USUARIO, settings.SMTP_SENHA)
        smtp.send_message(msg)

    logger.info(
        "E-mail de resumo enviado de %s para %s via %s:%d (TLS=%s).",
        mask_email(settings.EMAIL_REMETENTE),
        mask_email(settings.EMAIL_DESTINATARIO),
        settings.HOST,
        settings.PORTA_SMTP,
        settings.TSL,
    )
    return {
        "assunto": msg["Subject"],
        "anexo": anexo_path.name,
        "resumo": resumo,
    }


def executar_email(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Envia o resumo da execução por e-mail com relatorio_faturas.xlsx em anexo."""
    return enviar_email_resumo(settings, logger)
