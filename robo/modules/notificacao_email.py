import logging
import smtplib
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from config.settings import Settings
from modules.estado import GerenciadorEstado


def _abrir_smtp(cfg: Settings) -> smtplib.SMTP:
    smtp = smtplib.SMTP(cfg.SMTP_HOST, cfg.SMTP_PORT, timeout=cfg.TIMEOUT_SEGUNDOS)
    if cfg.SMTP_USAR_TLS:
        try:
            smtp.starttls()
        except smtplib.SMTPException:
            pass
    if cfg.SMTP_USUARIO and cfg.SMTP_SENHA:
        smtp.login(cfg.SMTP_USUARIO, cfg.SMTP_SENHA)
    return smtp


def enviar_comprovantes_fornecedores(
    lancamentos: list[dict[str, Any]],
    cfg: Settings,
    estado: GerenciadorEstado,
    logger: logging.Logger,
) -> int:
    enviados_cache = estado.dados.setdefault("emails_enviados", {})
    enviados = 0

    with _abrir_smtp(cfg) as smtp:
        for item in lancamentos:
            numero = item["numero"]
            destinatario = item.get("email_contato", "").strip()
            if not destinatario or item.get("status_erp") not in ("LANCADO", "JA_LANCADO"):
                continue

            if numero in enviados_cache:
                logger.info(f"[SMTP] Comprovante de {numero} ja enviado anteriormente.")
                continue

            msg = EmailMessage()
            msg["Subject"] = f"[ContaFacil BPO] Comprovante de Lancamento - {numero}"
            msg["From"] = cfg.EMAIL_REMETENTE
            msg["To"] = destinatario
            msg.set_content(
                f"Ola, {item.get('razao_social', 'Fornecedor')}.\n\n"
                f"Confirmamos o processamento e lancamento da fatura {numero}.\n"
                f"- Vencimento: {item.get('vencimento')}\n"
                f"- Valor em BRL: R$ {item.get('valor_brl', 0):.2f}\n"
                f"- Protocolo Portal: {item.get('protocolo_portal', 'N/A')}\n"
                f"- Protocolo ERP: {item.get('protocolo_erp', 'N/A')}\n\n"
                f"Atenciosamente,\nEquipe Contas a Pagar - ContaFacil BPO"
            )
            smtp.send_message(msg)
            enviados_cache[numero] = {"para": destinatario}
            estado.salvar()
            logger.info(f"[SMTP] Comprovante de {numero} enviado para {destinatario}.")
            enviados += 1

    return enviados


def enviar_resumo_financeiro(
    relatorio_xlsx: Path,
    total_faturas: int,
    total_lancadas: int,
    cfg: Settings,
    logger: logging.Logger,
) -> None:
    msg = EmailMessage()
    msg["Subject"] = "[ContaFacil BPO] Resumo Executivo - Lote Contas a Pagar"
    msg["From"] = cfg.EMAIL_REMETENTE
    msg["To"] = cfg.EMAIL_DESTINATARIO
    msg.set_content(
        f"Resumo da execucao do robo de Contas a Pagar:\n"
        f"- Faturas validas processadas: {total_faturas}\n"
        f"- Lancamentos confirmados no ERP: {total_lancadas}\n\n"
        f"Segue em anexo o relatorio consolidado ({relatorio_xlsx.name})."
    )

    if relatorio_xlsx.exists():
        msg.add_attachment(
            relatorio_xlsx.read_bytes(),
            maintype="application",
            subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=relatorio_xlsx.name,
        )

    with _abrir_smtp(cfg) as smtp:
        smtp.send_message(msg)

    logger.info(f"[SMTP] Resumo financeiro enviado para {cfg.EMAIL_DESTINATARIO}.")
