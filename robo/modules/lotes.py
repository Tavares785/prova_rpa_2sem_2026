import csv
import logging
from pathlib import Path
from decimal import Decimal
from typing import Any

from openpyxl import load_workbook

from robo.config import settings
from robo.modules.validacoes import (
    validar_cnpj,
    converter_valor,
    normalizar_data,
)

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parents[2]
PASTA_LOTES = BASE_DIR / "dados" / "lotes"
ARQUIVO_SAIDA = BASE_DIR / "robo" / "saida" / "lote_resultado.csv"


def carregar_fornecedores() -> dict[str, str]:
    fornecedores = {}

    wb = load_workbook(settings.FORNECEDORES_FILE, data_only=True)
    ws = wb["fornecedores"]

    for linha in ws.iter_rows(min_row=2, values_only=True):
        documento, _, categoria, _, _ = linha

        if documento and categoria:
            cnpj = "".join(filter(str.isdigit, str(documento)))
            fornecedores[cnpj] = str(categoria).strip()

    return fornecedores


def mascarar_cnpj(cnpj: str) -> str:
    numeros = "".join(filter(str.isdigit, str(cnpj)))

    if len(numeros) == 14:
        return (
            f"{numeros[:2]}.{numeros[2:5]}."
            f"{numeros[5:8]}/{numeros[8:12]}-{numeros[12:]}"
        )

    return cnpj.strip()


def processar_linha(
    linha: dict[str, str],
    fornecedores: dict[str, str],
) -> dict[str, Any]:

    cnpj_original = linha.get("cnpj_fornecedor", "").strip()
    valor_original = linha.get("valor", "").strip()

    resultado = {
        "lote": "",
        "id_pagamento": linha.get("id_pagamento", "").strip(),
        "cnpj": "",
        "valor": "",
        "vencimento": "",
        "status": "",
    }

    try:
        valor = converter_valor(valor_original)

        if valor <= 0:
            raise ValueError("Valor menor ou igual a zero")

    except ValueError:
        resultado["status"] = "ERRO_CRITICO"
        logger.error(
            "Pagamento %s possui valor inválido: %s",
            resultado["id_pagamento"],
            valor_original,
        )
        return resultado

    if not validar_cnpj(cnpj_original):
        resultado["valor"] = valor_original
        resultado["status"] = "REJEITADO_CADASTRO"
        logger.warning(
            "Pagamento %s possui CNPJ inválido",
             resultado["id_pagamento"],
        )
        return resultado

    try:
        vencimento = normalizar_data(linha.get("vencimento", ""))
    except ValueError:
        resultado["status"] = "REJEITADO_CADASTRO"
        logger.warning(
             "Pagamento %s possui data inválida",
              resultado["id_pagamento"],
        )
        return resultado

    cnpj_numeros = "".join(filter(str.isdigit, cnpj_original))

    resultado["cnpj"] = mascarar_cnpj(cnpj_original)
    resultado["valor"] = f"{valor:.2f}"
    resultado["vencimento"] = vencimento


    if valor > Decimal(str(settings.LIMITE_ALCADA)):
        resultado["status"] = "AUDITORIA"

    elif (
        fornecedores.get(cnpj_numeros) == "Marketing"
        and valor > Decimal(str(settings.LIMITE_MARKETING))
    ):
        resultado["status"] = "AUDITORIA"

    else:
        resultado["status"] = "APROVADO"

    if resultado["status"] == "AUDITORIA":
        logger.warning(
            "Pagamento %s encaminhado para auditoria",
            resultado["id_pagamento"],
        )
    else:
        logger.info(
            "Pagamento %s: %s",
            resultado["id_pagamento"],
            resultado["status"],
        )

    return resultado

def processar_lotes() -> list[dict[str, Any]]:
    fornecedores = carregar_fornecedores()
    resultados = []

    for arquivo in sorted(PASTA_LOTES.glob("lote_*.csv")):
        logger.info("Iniciando processamento de %s", arquivo.name)

        try:
            with arquivo.open(
                "r",
                encoding="utf-8-sig",
                newline="",
            ) as f:
                leitor = csv.DictReader(f, delimiter=";")
                linhas = list(leitor)

        except (OSError, UnicodeError, csv.Error) as erro:
            logger.error("Erro ao ler %s: %s", arquivo.name, erro)
            continue

        interrompido = False

        for linha in linhas:
            if interrompido:
                resultado = {
                    "lote": arquivo.stem,
                    "id_pagamento": linha.get(
                        "id_pagamento", ""
                    ).strip(),
                    "cnpj": "",
                    "valor": "",
                    "vencimento": "",
                    "status": "NAO_PROCESSADO",
                }

            else:
                resultado = processar_linha(
                    linha,
                    fornecedores,
                )

                resultado["lote"] = arquivo.stem

                if resultado["status"] == "ERRO_CRITICO":
                    interrompido = True

            resultados.append(resultado)

    ARQUIVO_SAIDA.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    campos = [
        "lote",
        "id_pagamento",
        "cnpj",
        "valor",
        "vencimento",
        "status",
    ]

    with ARQUIVO_SAIDA.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as f:
        escritor = csv.DictWriter(
            f,
            fieldnames=campos,
        )
        escritor.writeheader()
        escritor.writerows(resultados)

    logger.info(
        "Processamento concluído. Total de registros: %d",
        len(resultados),
    )

    return resultados
