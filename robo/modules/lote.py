"""Módulo de processamento e validação de lotes de pagamento (Aulas 02 e 04)."""

from __future__ import annotations

import csv
import logging
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl

from config.settings import Settings

SAIDA_COLUNAS = ("lote", "id_pagamento", "cnpj", "valor", "vencimento", "status")
_CNPJ_ALLOWED_RE = re.compile(r"^[0-9.\-/\s]+$")


def limpar_cnpj(cnpj_raw: str) -> str:
    """Remove caracteres de pontuação e espaços de um CNPJ."""
    return re.sub(r"\D", "", cnpj_raw.strip())


def formatar_cnpj(digits: str) -> str:
    """Formata 14 dígitos numéricos no padrão 00.000.000/0000-00."""
    return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"


def validar_cnpj(cnpj_raw: str) -> tuple[bool, str]:
    """Valida CNPJ (14 dígitos + dígitos verificadores oficiais).

    Retorna (True, cnpj_formatado) se válido ou (False, cnpj_sem_espacos_pontas) se inválido.
    """
    original = cnpj_raw.strip()
    if not original or not _CNPJ_ALLOWED_RE.match(original):
        return False, original

    digits = re.sub(r"\D", "", original)
    if len(digits) != 14 or len(set(digits)) == 1:
        return False, original

    def _calc_dv(base: str, weights: tuple[int, ...]) -> int:
        total = sum(int(d) * w for d, w in zip(base, weights))
        resto = total % 11
        return 0 if resto < 2 else 11 - resto

    dv1 = _calc_dv(digits[:12], (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2))
    dv2 = _calc_dv(digits[:13], (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2))

    if int(digits[12]) != dv1 or int(digits[13]) != dv2:
        return False, original

    return True, formatar_cnpj(digits)


def normalizar_valor(valor_raw: str) -> float | None:
    """Converte string monetária suja para float com 2 casas decimais ou None se inválida."""
    texto = valor_raw.strip()
    if not texto:
        return None

    texto = re.sub(r"[Rr]\$", "", texto)
    texto = re.sub(r"\s+", "", texto)
    if not texto:
        return None

    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")

    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", texto):
        return None

    try:
        valor = float(texto)
    except ValueError:
        return None

    if not math.isfinite(valor):
        return None
    return round(valor, 2)


def normalizar_data(data_raw: str) -> str | None:
    """Converte data de dd/mm/aaaa ou aaaa-mm-dd para dd/mm/aaaa, ou None se inválida."""
    texto = data_raw.strip()
    if not texto:
        return None

    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(texto, fmt)
            return dt.strftime("%d/%m/%Y")
        except ValueError:
            continue
    return None


def carregar_categorias_fornecedores(
    planilha_path: Path,
    logger: logging.Logger | None = None,
) -> dict[str, str]:
    """Carrega mapa {documento_digitos: categoria} de dados/fornecedores.xlsx."""
    categorias: dict[str, str] = {}
    wb = None
    try:
        wb = openpyxl.load_workbook(planilha_path, read_only=True, data_only=True)
        ws = wb.active
        rows = ws.iter_rows(values_only=True)
        header_raw = next(rows, None)
        if not header_raw:
            return categorias

        headers = [str(col).strip().lower() if col is not None else "" for col in header_raw]
        try:
            idx_doc = headers.index("documento")
            idx_cat = headers.index("categoria")
        except ValueError as exc:
            raise ValueError(
                f"Colunas obrigatórias ('documento', 'categoria') ausentes em {planilha_path}"
            ) from exc

        for row in rows:
            if row is None or len(row) <= max(idx_doc, idx_cat):
                continue
            doc_val = row[idx_doc]
            cat_val = row[idx_cat]
            if doc_val is None or cat_val is None:
                continue
            doc_digits = re.sub(r"\D", "", str(doc_val).strip())
            if doc_digits:
                categorias[doc_digits] = str(cat_val).strip()
    except OSError as exc:
        if logger is not None:
            logger.error("Erro ao abrir planilha de fornecedores %s: %s", planilha_path, exc)
        raise
    finally:
        if wb is not None:
            wb.close()
        if logger is not None:
            logger.info("Fim da tentativa de leitura de fornecedores: %s", planilha_path.name)
    return categorias


def decidir_status_registro(
    *,
    valor: float | None,
    cnpj_valido: bool,
    cnpj_digits: str,
    categorias_fornecedores: dict[str, str],
    limite_alcada: float,
    limite_marketing: float,
) -> str:
    """Aplica as regras de negócio do lote na ordem especificada pelo enunciado."""
    if valor is None or valor <= 0:
        return "ERRO_CRITICO"
    if not cnpj_valido:
        return "REJEITADO_CADASTRO"
    if valor > limite_alcada:
        return "AUDITORIA"

    categoria = categorias_fornecedores.get(cnpj_digits, "")
    if categoria.strip().lower() == "marketing" and valor > limite_marketing:
        return "AUDITORIA"

    return "APROVADO"


def processar_linhas_lote(
    nome_lote: str,
    linhas: list[dict[str, str]],
    categorias_fornecedores: dict[str, str],
    *,
    limite_alcada: float,
    limite_marketing: float,
    logger: logging.Logger | None = None,
) -> list[dict[str, str]]:
    """Processa as linhas de um único lote aplicando break em ERRO_CRITICO."""
    resultados: list[dict[str, str]] = []

    for idx, linha in enumerate(linhas):
        id_pagamento = (linha.get("id_pagamento") or "").strip()
        cnpj_raw = (linha.get("cnpj_fornecedor") or "").strip()
        valor_raw = (linha.get("valor") or "").strip()
        vencimento_raw = (linha.get("vencimento") or "").strip()

        valor = normalizar_valor(valor_raw)
        cnpj_valido, cnpj_saida = validar_cnpj(cnpj_raw)
        cnpj_digits = limpar_cnpj(cnpj_saida) if cnpj_valido else ""
        vencimento_saida = normalizar_data(vencimento_raw) or ""

        status = decidir_status_registro(
            valor=valor,
            cnpj_valido=cnpj_valido,
            cnpj_digits=cnpj_digits,
            categorias_fornecedores=categorias_fornecedores,
            limite_alcada=limite_alcada,
            limite_marketing=limite_marketing,
        )

        if status == "ERRO_CRITICO":
            resultados.append(
                {
                    "lote": nome_lote,
                    "id_pagamento": id_pagamento,
                    "cnpj": "",
                    "valor": "",
                    "vencimento": "",
                    "status": "ERRO_CRITICO",
                }
            )
            if logger is not None:
                logger.info("Lote %s | %s -> ERRO_CRITICO", nome_lote, id_pagamento)
                logger.error("Lote %s interrompido por ERRO_CRITICO em %s", nome_lote, id_pagamento)

            for restante in linhas[idx + 1 :]:
                rest_id = (restante.get("id_pagamento") or "").strip()
                resultados.append(
                    {
                        "lote": nome_lote,
                        "id_pagamento": rest_id,
                        "cnpj": "",
                        "valor": "",
                        "vencimento": "",
                        "status": "NAO_PROCESSADO",
                    }
                )
                if logger is not None:
                    logger.info("Lote %s | %s -> NAO_PROCESSADO", nome_lote, rest_id)
            break

        valor_saida = f"{valor:.2f}" if valor is not None else ""
        resultados.append(
            {
                "lote": nome_lote,
                "id_pagamento": id_pagamento,
                "cnpj": cnpj_saida,
                "valor": valor_saida,
                "vencimento": vencimento_saida,
                "status": status,
            }
        )

        if logger is not None:
            logger.info("Lote %s | %s -> %s", nome_lote, id_pagamento, status)
            if status in {"AUDITORIA", "REJEITADO_CADASTRO"}:
                logger.warning("Lote %s | %s requer atenção: %s", nome_lote, id_pagamento, status)

    return resultados


def ler_e_processar_arquivo_lote(
    arquivo_csv: Path,
    categorias_fornecedores: dict[str, str],
    *,
    limite_alcada: float,
    limite_marketing: float,
    logger: logging.Logger | None = None,
) -> list[dict[str, str]]:
    """Lê um CSV de lote com tratamento de ausência/erro e bloco finally."""
    nome_lote = arquivo_csv.stem
    try:
        with open(arquivo_csv, mode="r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh, delimiter=";")
            linhas = list(reader)
        return processar_linhas_lote(
            nome_lote,
            linhas,
            categorias_fornecedores,
            limite_alcada=limite_alcada,
            limite_marketing=limite_marketing,
            logger=logger,
        )
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        if logger is not None:
            logger.error("Falha ao ler arquivo de lote %s: %s", arquivo_csv, exc)
        return []
    finally:
        if logger is not None:
            logger.info("Fim da tentativa de processamento do arquivo %s", arquivo_csv.name)


def salvar_lote_resultado(saida_path: Path, registros: list[dict[str, str]]) -> Path:
    """Grava robo/saida/lote_resultado.csv em UTF-8 com separador vírgula."""
    saida_path.parent.mkdir(parents=True, exist_ok=True)
    with open(saida_path, mode="w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=SAIDA_COLUNAS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(registros)
    return saida_path


def executar_lote(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Executa o processamento completo dos lotes e grava robo/saida/lote_resultado.csv."""
    fornecedores_path = settings.DADOS_DIR / "fornecedores.xlsx"
    lotes_dir = settings.DADOS_DIR / "lotes"
    saida_path = settings.SAIDA_DIR / "lote_resultado.csv"

    try:
        categorias = carregar_categorias_fornecedores(fornecedores_path, logger=logger)
    except OSError:
        categorias = {}

    if not lotes_dir.exists():
        logger.error("Diretório de lotes não encontrado: %s", lotes_dir)
        salvar_lote_resultado(saida_path, [])
        return {"arquivo_saida": str(saida_path), "total_registros": 0, "por_status": {}}

    arquivos_lote = sorted(lotes_dir.glob("*.csv"))
    if not arquivos_lote:
        logger.error("Nenhum arquivo CSV encontrado em %s", lotes_dir)

    todos_registros: list[dict[str, str]] = []
    for arquivo in arquivos_lote:
        todos_registros.extend(
            ler_e_processar_arquivo_lote(
                arquivo,
                categorias,
                limite_alcada=settings.LIMITE_ALCADA,
                limite_marketing=settings.LIMITE_MARKETING,
                logger=logger,
            )
        )

    salvar_lote_resultado(saida_path, todos_registros)

    por_status: dict[str, int] = {}
    for reg in todos_registros:
        st = reg["status"]
        por_status[st] = por_status.get(st, 0) + 1

    logger.info(
        "Processamento de lotes concluído: %d registros salvos em %s (%s)",
        len(todos_registros),
        saida_path.name,
        por_status,
    )
    return {
        "arquivo_saida": str(saida_path),
        "total_registros": len(todos_registros),
        "por_status": por_status,
    }
