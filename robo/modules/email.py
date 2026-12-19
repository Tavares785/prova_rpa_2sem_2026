
import csv
import logging
import smtplib
from email.message import EmailMessage

from openpyxl import load_workbook

from robo.config import settings


logger = logging.getLogger(__name__)

SAIDA_DIR = settings.SAIDA_DIR


def ler_csv(nome: str) -> list[dict]:
    """Lê um CSV identificando automaticamente o delimitador."""
    caminho = SAIDA_DIR / nome

    if not caminho.exists():
        logger.warning("Relatório não encontrado: %s", nome)
        return []

    try:
        with caminho.open(
            "r",
            encoding="utf-8-sig",
            newline="",
        ) as arquivo:
            amostra = arquivo.read(4096)
            arquivo.seek(0)

            try:
                delimitador = csv.Sniffer().sniff(
                    amostra,
                    delimiters=",;",
                ).delimiter
            except csv.Error:
                delimitador = ","

            leitor = csv.DictReader(
                arquivo,
                delimiter=delimitador,
            )

            return list(leitor)

    except (OSError, csv.Error):
        logger.exception("Erro ao ler o relatório %s.", nome)
        return []


def contar_status(registros: list[dict]) -> dict:
    """Conta os registros agrupados pelo status."""
    resultado = {}

    for registro in registros:
        status = str(
            registro.get("status", "SEM_STATUS")
        ).strip()

        resultado[status] = resultado.get(status, 0) + 1

    return resultado


def contar_planilha(nome_arquivo: str, aba: str) -> int:
    """Conta os registros de uma aba do relatório Excel."""
    caminho = SAIDA_DIR / nome_arquivo

    if not caminho.exists():
        logger.warning("Planilha não encontrada: %s", nome_arquivo)
        return 0

    try:
        workbook = load_workbook(
            caminho,
            read_only=True,
            data_only=True,
        )

        try:
            if aba not in workbook.sheetnames:
                return 0

            planilha = workbook[aba]

            return sum(
                1
                for linha in planilha.iter_rows(
                    min_row=2,
                    values_only=True,
                )
                if any(valor is not None for valor in linha)
            )

        finally:
            workbook.close()

    except Exception:
        logger.exception(
            "Erro ao consultar a aba %s da planilha.",
            aba,
        )
        return 0


def montar_resumo() -> str:
    """Monta o resumo dos resultados da automação."""
    lotes = ler_csv("lote_resultado.csv")
    catalogo = ler_csv("catalogo.csv")
    erp = ler_csv("lancamentos_erp.csv")
    portal = ler_csv("portal_aprovacoes.csv")

    status_lotes = contar_status(lotes)
    status_erp = contar_status(erp)
    status_portal = contar_status(portal)

    total_faturas = contar_planilha(
        "relatorio_faturas.xlsx",
        "faturas",
    )

    total_pendencias = contar_planilha(
        "relatorio_faturas.xlsx",
        "pendencias",
    )

    total_anomalias = contar_planilha(
        "relatorio_faturas.xlsx",
        "anomalias",
    )

    linhas = [
        "Olá,",
        "",
        "Segue o resumo da execução do ContaFacil Bot.",
        "",
        "PAGAMENTOS POR LOTE",
        f"Total processado: {len(lotes)}",
    ]

    for status, quantidade in sorted(status_lotes.items()):
        linhas.append(f"{status}: {quantidade}")

    linhas.extend([
        "",
        "CATÁLOGO",
        f"Produtos coletados: {len(catalogo)}",
        "",
        "INTEGRAÇÃO COM ERP",
        f"Total de registros: {len(erp)}",
        f"Lançados: {status_erp.get('LANCADO', 0)}",
        f"Já existentes: {status_erp.get('JA_LANCADO', 0)}",
    ])

    for status, quantidade in sorted(status_erp.items()):
        if status not in ("LANCADO", "JA_LANCADO"):
            linhas.append(f"{status}: {quantidade}")

    linhas.extend([
        "",
        "PORTAL DE FORNECEDORES",
        f"Total de faturas: {len(portal)}",
        f"Aprovadas: {status_portal.get('APROVADA', 0)}",
        (
            "Aguardando aprovação humana: "
            f"{status_portal.get('AGUARDANDO_HUMANO', 0)}"
        ),
        f"Falhas: {status_portal.get('FALHA', 0)}",
        "",
        "RELATÓRIO DE FATURAS",
        f"Faturas processadas: {total_faturas}",
        f"Pendências: {total_pendencias}",
        f"Anomalias: {total_anomalias}",
        "",
        "O relatório completo de faturas está anexado.",
        "",
        "Atenciosamente,",
        settings.BOT_NAME,
    ])

    return "\n".join(linhas)


def enviar_email() -> bool:
    """Envia o resumo da execução com o relatório de faturas anexado."""
    remetente = settings.SMTP_REMETENTE.strip()
    destinatario = settings.SMTP_DESTINATARIO.strip()

    if not remetente or not destinatario:
        logger.error(
            "Remetente ou destinatário SMTP não configurado."
        )
        return False

    anexo = SAIDA_DIR / "relatorio_faturas.xlsx"

    if not anexo.exists():
        logger.error(
            "Relatório de faturas não encontrado para anexar."
        )
        return False

    mensagem = EmailMessage()

    mensagem["Subject"] = (
        "[RPA ContaFacil] Resumo da execucao"
    )
    mensagem["From"] = remetente
    mensagem["To"] = destinatario
    mensagem.set_content(montar_resumo())

    try:
        with anexo.open("rb") as arquivo:
            conteudo = arquivo.read()

        mensagem.add_attachment(
            conteudo,
            maintype="application",
            subtype=(
                "vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            ),
            filename=anexo.name,
        )

        with smtplib.SMTP(
            settings.SMTP_HOST,
            settings.SMTP_PORT,
            timeout=settings.TIMEOUT_SEGUNDOS,
        ) as servidor:

            if settings.MODO_PRODUCAO:
                servidor.starttls()

                if settings.SMTP_USUARIO and settings.SMTP_SENHA:
                    servidor.login(
                        settings.SMTP_USUARIO,
                        settings.SMTP_SENHA,
                    )

            servidor.send_message(mensagem)

        logger.info(
            "E-mail enviado com sucesso para %s.",
            destinatario,
        )

        return True

    except (OSError, smtplib.SMTPException):
        logger.exception("Falha no envio do e-mail.")
        return False
