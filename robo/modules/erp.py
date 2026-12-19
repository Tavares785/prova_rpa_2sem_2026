
import csv
import logging
import queue
import threading
import time
from datetime import date, datetime
from typing import Any

import pandas as pd
import requests

from robo.config import settings
from robo.estado.controle import (
    consultar_item,
    item_concluido,
    registrar_item,
)

logger = logging.getLogger(__name__)

ARQUIVO_ENTRADA = settings.SAIDA_DIR / "relatorio_faturas.xlsx"
ARQUIVO_SAIDA = settings.SAIDA_DIR / "lancamentos_erp.csv"

NUM_WORKERS = 2

COLUNAS_SAIDA = [
    "numero",
    "status",
    "id_erp",
    "tentativas",
]


def normalizar_data(valor: Any) -> str:
    """Converte a data da planilha para texto."""
    if pd.isna(valor):
        return ""

    if isinstance(valor, (pd.Timestamp, datetime, date)):
        return valor.strftime("%d/%m/%Y")

    return str(valor).strip()


# ============================================================
# COMPATIBILIDADE COM O PROCESSAMENTO DE PAGAMENTOS POR CSV
# ============================================================

def ler_pagamentos() -> list[dict[str, Any]]:
    """Lê somente os pagamentos aprovados do arquivo CSV."""
    if not ARQUIVO_ENTRADA.exists():
        raise FileNotFoundError(
            f"Arquivo de entrada não encontrado: {ARQUIVO_ENTRADA}"
        )

    pagamentos = []

    with open(
        ARQUIVO_ENTRADA,
        "r",
        newline="",
        encoding="utf-8-sig",
    ) as arquivo:
        leitor = csv.DictReader(arquivo)

        campos_obrigatorios = {
            "id_pagamento",
            "cnpj",
            "valor",
            "vencimento",
            "status",
        }

        if not leitor.fieldnames or not campos_obrigatorios.issubset(
            set(leitor.fieldnames)
        ):
            raise ValueError(
                "O CSV não contém todas as colunas obrigatórias."
            )

        for linha in leitor:
            if linha.get("status", "").strip().upper() != "APROVADO":
                continue

            pagamentos.append(
                {
                    "numero": linha["id_pagamento"].strip(),
                    "documento": linha["cnpj"].strip(),
                    "vencimento": linha["vencimento"].strip(),
                    "valor_brl": linha["valor"].strip(),
                }
            )

    logger.info(
        "%s pagamentos aprovados encontrados.",
        len(pagamentos),
    )

    return pagamentos


def enviar_pagamento(
    pagamento: dict[str, Any],
    sessao: requests.Session,
) -> dict[str, Any]:
    """Envia um pagamento ao ERP com controle de duplicidade e tentativas."""
    numero = pagamento["numero"]
    chave_estado = f"ERP:{numero}"

    resultado = {
        "numero": numero,
        "status": "ERRO",
        "id_erp": "",
        "tentativas": 0,
    }

    if item_concluido(chave_estado):
        resultado["status"] = "JA_LANCADO"

        logger.info(
            "Pagamento %s já concluído. Envio ignorado.",
            numero,
        )

        return resultado

    payload = {
        "numero": numero,
        "documento": pagamento["documento"],
        "vencimento": pagamento["vencimento"],
        "valor_brl": pagamento["valor_brl"],
    }

    cabecalhos = {
        "Authorization": f"Bearer {settings.ERP_TOKEN}",
        "Content-Type": "application/json",
    }

    max_tentativas = max(1, settings.MAX_RETRIES)

    for tentativa in range(1, max_tentativas + 1):
        resultado["tentativas"] = tentativa

        try:
            resposta = sessao.post(
                settings.ERP_API_URL,
                json=payload,
                headers=cabecalhos,
                timeout=settings.TIMEOUT_SEGUNDOS,
            )

            if resposta.status_code == 201:
                dados = resposta.json()
                resultado["status"] = "LANCADO"
                resultado["id_erp"] = dados.get("id_erp", "")

                registrar_item(
                    chave_estado,
                    "LANCADO",
                    {
                        "id_erp": resultado["id_erp"],
                        "tentativas": tentativa,
                    },
                )

                logger.info(
                    "Pagamento %s lançado no ERP.",
                    numero,
                )

                return resultado

            if resposta.status_code == 409:
                resultado["status"] = "JA_LANCADO"

                registrar_item(
                    chave_estado,
                    "JA_LANCADO",
                    {
                        "id_erp": "",
                        "tentativas": tentativa,
                    },
                )

                logger.info(
                    "Pagamento %s já existe no ERP.",
                    numero,
                )

                return resultado

            if resposta.status_code == 503:
                logger.warning(
                    "ERP indisponível para %s. Tentativa %s/%s.",
                    numero,
                    tentativa,
                    max_tentativas,
                )

                if tentativa < max_tentativas:
                    time.sleep(2 ** (tentativa - 1))
                    continue

                return resultado

            logger.error(
                "Erro HTTP %s ao enviar pagamento %s.",
                resposta.status_code,
                numero,
            )

            return resultado

        except requests.ConnectionError as erro:
            logger.warning(
                "Falha de conexão para %s: %s",
                numero,
                erro,
            )

            if tentativa < max_tentativas:
                time.sleep(2 ** (tentativa - 1))
                continue

            return resultado

        except requests.Timeout:
            logger.error(
                "Tempo limite excedido para o pagamento %s.",
                numero,
            )
            return resultado

        except requests.RequestException as erro:
            logger.error(
                "Erro na requisição do pagamento %s: %s",
                numero,
                erro,
            )
            return resultado

        except (ValueError, TypeError, KeyError) as erro:
            logger.error(
                "Resposta inválida para o pagamento %s: %s",
                numero,
                erro,
            )
            return resultado

    return resultado


# ============================================================
# PROCESSAMENTO DE FATURAS POR PLANILHA
# ============================================================

def ler_faturas() -> list[dict[str, Any]]:
    """Lê as faturas da planilha que serão enviadas ao ERP."""
    if not ARQUIVO_ENTRADA.exists():
        raise FileNotFoundError(
            f"Planilha não encontrada: {ARQUIVO_ENTRADA}"
        )

    planilha = pd.read_excel(
        ARQUIVO_ENTRADA,
        sheet_name="faturas",
    )

    campos_obrigatorios = [
        "numero",
        "documento",
        "vencimento",
        "valor_brl",
    ]

    faltando = [
        campo
        for campo in campos_obrigatorios
        if campo not in planilha.columns
    ]

    if faltando:
        raise ValueError(
            f"Colunas ausentes na planilha: {', '.join(faltando)}"
        )

    faturas = []

    for _, linha in planilha.iterrows():
        numero = str(linha["numero"]).strip()

        if not numero or numero.lower() == "nan":
            logger.warning("Fatura sem número ignorada.")
            continue

        documento = str(linha["documento"]).strip()

        if documento.lower() == "nan":
            documento = ""

        try:
            valor_brl = float(linha["valor_brl"])
        except (TypeError, ValueError):
            logger.error(
                "Valor inválido na fatura %s. Item ignorado.",
                numero,
            )
            continue

        faturas.append(
            {
                "numero": numero,
                "documento": documento,
                "vencimento": normalizar_data(
                    linha["vencimento"]
                ),
                "valor_brl": round(valor_brl, 2),
            }
        )

    logger.info(
        "%s faturas encontradas na planilha.",
        len(faturas),
    )

    return faturas


def salvar_resultados(
    resultados: list[dict[str, Any]],
) -> None:
    """Salva os resultados no CSV exigido pela atividade."""
    settings.SAIDA_DIR.mkdir(parents=True, exist_ok=True)

    with open(
        ARQUIVO_SAIDA,
        "w",
        newline="",
        encoding="utf-8",
    ) as arquivo:
        escritor = csv.DictWriter(
            arquivo,
            fieldnames=COLUNAS_SAIDA,
            delimiter=",",
        )

        escritor.writeheader()

        for resultado in resultados:
            escritor.writerow(
                {
                    coluna: resultado.get(coluna, "")
                    for coluna in COLUNAS_SAIDA
                }
            )

    logger.info("Resultado do ERP salvo em %s.", ARQUIVO_SAIDA)


def enviar_fatura(
    fatura: dict[str, Any],
    sessao: requests.Session,
) -> dict[str, Any]:
    """Envia uma fatura ao ERP e controla as tentativas."""
    numero = fatura["numero"]
    chave_estado = f"ERP:{numero}"

    resultado = {
        "numero": numero,
        "status": "ERRO",
        "id_erp": "",
        "tentativas": 0,
    }

    if item_concluido(chave_estado):
        estado = consultar_item(chave_estado) or {}
        detalhes = estado.get("detalhes") or {}

        resultado["status"] = estado.get(
            "status",
            "JA_LANCADO",
        )
        resultado["id_erp"] = detalhes.get("id_erp", "")
        resultado["tentativas"] = 0

        logger.info(
            "Fatura %s já processada. Envio ignorado.",
            numero,
        )

        return resultado

    payload = {
        "numero": numero,
        "documento": fatura["documento"],
        "vencimento": fatura["vencimento"],
        "valor_brl": fatura["valor_brl"],
    }

    cabecalhos = {
        "Authorization": f"Bearer {settings.ERP_TOKEN}",
        "Content-Type": "application/json",
    }

    max_tentativas = max(1, settings.MAX_RETRIES)

    for tentativa in range(1, max_tentativas + 1):
        resultado["tentativas"] = tentativa

        try:
            resposta = sessao.post(
                settings.ERP_API_URL,
                json=payload,
                headers=cabecalhos,
                timeout=settings.TIMEOUT_SEGUNDOS,
            )

            if resposta.status_code == 201:
                dados = resposta.json()
                resultado["status"] = "LANCADO"
                resultado["id_erp"] = dados.get("id_erp", "")

                registrar_item(
                    chave_estado,
                    "LANCADO",
                    {
                        "id_erp": resultado["id_erp"],
                        "tentativas": tentativa,
                    },
                )

                logger.info(
                    "Fatura %s lançada no ERP. ID: %s",
                    numero,
                    resultado["id_erp"],
                )

                return resultado

            if resposta.status_code == 409:
                resultado["status"] = "JA_LANCADO"

                registrar_item(
                    chave_estado,
                    "JA_LANCADO",
                    {
                        "id_erp": "",
                        "tentativas": tentativa,
                    },
                )

                logger.info(
                    "Fatura %s já existe no ERP.",
                    numero,
                )

                return resultado

            if resposta.status_code in (400, 401):
                resultado["status"] = (
                    "ERRO_DADOS"
                    if resposta.status_code == 400
                    else "ERRO_AUTENTICACAO"
                )

                logger.error(
                    "Fatura %s: erro definitivo HTTP %s: %s",
                    numero,
                    resposta.status_code,
                    resposta.text,
                )

                return resultado

            if resposta.status_code == 503:
                logger.warning(
                    "ERP indisponível para %s. Tentativa %s/%s.",
                    numero,
                    tentativa,
                    max_tentativas,
                )

                if tentativa < max_tentativas:
                    time.sleep(2 ** (tentativa - 1))
                    continue

                resultado["status"] = "ERRO_SERVIDOR"
                return resultado

            resultado["status"] = f"ERRO_HTTP_{resposta.status_code}"

            logger.error(
                "Fatura %s: resposta HTTP inesperada: %s",
                numero,
                resposta.status_code,
            )

            return resultado

        except requests.ConnectionError as erro:
            logger.warning(
                "Falha de conexão para %s. Tentativa %s/%s: %s",
                numero,
                tentativa,
                max_tentativas,
                erro,
            )

            if tentativa < max_tentativas:
                time.sleep(2 ** (tentativa - 1))
                continue

            resultado["status"] = "ERRO_CONEXAO"
            return resultado

        except requests.Timeout:
            resultado["status"] = "ERRO_TIMEOUT"

            logger.error(
                "Tempo limite excedido para a fatura %s.",
                numero,
            )

            return resultado

        except requests.RequestException as erro:
            resultado["status"] = "ERRO_REQUISICAO"

            logger.error(
                "Erro ao enviar a fatura %s: %s",
                numero,
                erro,
            )

            return resultado

        except (ValueError, TypeError) as erro:
            resultado["status"] = "ERRO_RESPOSTA"

            logger.error(
                "Resposta inválida do ERP para %s: %s",
                numero,
                erro,
            )

            return resultado

    return resultado


def trabalhador(
    fila: queue.Queue,
    resultados: list[dict[str, Any]],
    bloqueio: threading.Lock,
) -> None:
    """Consumidor da fila: processa as faturas em paralelo."""
    with requests.Session() as sessao:
        while True:
            fatura = fila.get()

            try:
                if fatura is None:
                    return

                resultado = enviar_fatura(fatura, sessao)

                with bloqueio:
                    resultados.append(resultado)

            except Exception:
                logger.exception(
                    "Erro inesperado ao processar uma fatura."
                )

                if fatura is not None:
                    with bloqueio:
                        resultados.append(
                            {
                                "numero": fatura.get("numero", ""),
                                "status": "ERRO_INTERNO",
                                "id_erp": "",
                                "tentativas": 0,
                            }
                        )

            finally:
                fila.task_done()


def processar_erp() -> bool:
    """Coordena a leitura, fila, trabalhadores e gravação do ERP."""
    try:
        if not settings.ERP_TOKEN:
            logger.error("ERP_TOKEN não configurado.")
            return False

        faturas = ler_faturas()

        fila: queue.Queue = queue.Queue()
        resultados: list[dict[str, Any]] = []
        bloqueio = threading.Lock()

        for fatura in faturas:
            fila.put(fatura)

        for _ in range(NUM_WORKERS):
            fila.put(None)

        threads = []

        for numero in range(NUM_WORKERS):
            thread = threading.Thread(
                target=trabalhador,
                args=(fila, resultados, bloqueio),
                name=f"ERP-Worker-{numero + 1}",
            )

            threads.append(thread)
            thread.start()

        fila.join()

        for thread in threads:
            thread.join()

        resultados.sort(key=lambda item: item["numero"])

        salvar_resultados(resultados)

        total = len(resultados)
        lancados = sum(
            item["status"] == "LANCADO"
            for item in resultados
        )
        ja_lancados = sum(
            item["status"] == "JA_LANCADO"
            for item in resultados
        )
        erros = total - lancados - ja_lancados

        logger.info(
            "ERP finalizado: %s itens, %s lançados, "
            "%s já existentes, %s com erro.",
            total,
            lancados,
            ja_lancados,
            erros,
        )

        return erros == 0

    except Exception:
        logger.exception("Não foi possível processar o ERP.")
        return False
