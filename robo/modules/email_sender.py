import csv
import logging
import smtplib
from email.message import EmailMessage
from pathlib import Path

import pandas as pd

from config.settings import Config


def _contar_csv(caminho: Path, filtro_status: str | None = None) -> dict[str, int] | int:
    if not caminho.exists():
        return {} if filtro_status is None else 0

    with caminho.open("r", encoding="utf-8", newline="") as f:
        linhas = list(csv.DictReader(f))

    if filtro_status is not None:
        return sum(1 for r in linhas if r.get("status") == filtro_status)

    contagem: dict[str, int] = {}
    for r in linhas:
        st = r.get("status", "DESCONHECIDO")
        contagem[st] = contagem.get(st, 0) + 1
    return contagem


def executar_email(cfg: Config, logger: logging.Logger) -> None:
    saida = cfg.saida_dir

    # 1. Lotes
    status_lotes = _contar_csv(saida / "lote_resultado.csv")
    resumo_lotes = (
        "\n".join(f"  - {st}: {qtd}" for st, qtd in status_lotes.items())
        if status_lotes
        else "  - Nenhum lote processado"
    )

    # 2. Faturas (Excel)
    xlsx = saida / "relatorio_faturas.xlsx"
    qtd_pend = 0
    qtd_anom = 0
    if xlsx.exists():
        with pd.ExcelFile(xlsx) as xls:
            df_pend = pd.read_excel(xls, sheet_name="pendencias")
            df_anom = pd.read_excel(xls, sheet_name="anomalias")
        qtd_pend = len(df_pend)
        qtd_anom = df_anom["arquivo"].nunique() if not df_anom.empty else 0

    # 3. ERP, Portal e Catálogo
    qtd_erp = _contar_csv(saida / "lancamentos_erp.csv", "LANCADO") + _contar_csv(
        saida / "lancamentos_erp.csv", "JA_LANCADO"
    )
    qtd_portal = _contar_csv(saida / "portal_aprovacoes.csv", "APROVADA")

    qtd_catalogo = 0
    cat_csv = saida / "catalogo.csv"
    if cat_csv.exists():
        with cat_csv.open("r", encoding="utf-8", newline="") as f:
            qtd_catalogo = sum(1 for _ in csv.DictReader(f))

    # 4. Montagem do e-mail
    msg = EmailMessage()
    msg["From"] = cfg.email_remetente
    msg["To"] = cfg.email_destinatario
    msg["Subject"] = f"[RPA ContaFacil] Resumo da execucao - {cfg.bot_name}"

    corpo = (
        f"Resumo da execução ({cfg.bot_name}):\n\n"
        f"Pagamentos por status:\n{resumo_lotes}\n\n"
        f"Faturas lançadas no ERP: {qtd_erp}\n"
        f"Faturas pendentes (PDF): {qtd_pend}\n"
        f"Faturas com anomalias: {qtd_anom}\n"
        f"Aprovações no portal: {qtd_portal}\n"
        f"Produtos no catálogo: {qtd_catalogo}\n"
    )
    msg.set_content(corpo)

    if xlsx.exists():
        with xlsx.open("rb") as f:
            msg.add_attachment(
                f.read(),
                maintype="application",
                subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                filename=xlsx.name,
            )

    # 5. Envio SMTP
    with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=cfg.timeout_segundos) as smtp:
        if cfg.smtp_tls:
            smtp.starttls()
        if cfg.smtp_user and cfg.smtp_pass:
            smtp.login(cfg.smtp_user, cfg.smtp_pass)
        smtp.send_message(msg)

    logger.info("E-mail de resumo enviado com sucesso.")