import csv
import logging
import re
from datetime import datetime
from pathlib import Path
import openpyxl

from config.settings import Settings


def limpar_texto(valor: str | None) -> str:
    if valor is None:
        return ""
    return str(valor).strip()


def normalizar_valor(valor_bruto: str | None) -> float | None:
    texto = limpar_texto(valor_bruto)
    if not texto:
        return None
    texto = texto.replace("R$", "").replace(" ", "")
    if not texto:
        return None
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        return round(float(texto), 2)
    except ValueError:
        return None


def formatar_cnpj(cnpj_bruto: str) -> str:
    digitos = re.sub(r"\D", "", cnpj_bruto)
    if len(digitos) != 14:
        return cnpj_bruto.strip()
    return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


def validar_cnpj(cnpj_bruto: str | None) -> bool:
    texto = limpar_texto(cnpj_bruto)
    if not texto or re.search(r"[^\d.\-/]", texto):
        return False
    digitos = re.sub(r"\D", "", texto)
    if len(digitos) != 14 or digitos == digitos[0] * 14:
        return False

    pesos_1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    resto_1 = sum(int(digitos[i]) * pesos_1[i] for i in range(12)) % 11
    dv_1 = 0 if resto_1 < 2 else 11 - resto_1
    if int(digitos[12]) != dv_1:
        return False

    pesos_2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    resto_2 = sum(int(digitos[i]) * pesos_2[i] for i in range(13)) % 11
    dv_2 = 0 if resto_2 < 2 else 11 - resto_2
    return int(digitos[13]) == dv_2


def normalizar_data(data_bruta: str | None) -> str:
    texto = limpar_texto(data_bruta)
    if not texto:
        return ""
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, fmt).strftime("%d/%m/%Y")
        except ValueError:
            continue
    return texto


def carregar_categorias_fornecedores(caminho_xlsx: Path) -> dict[str, str]:
    mapa: dict[str, str] = {}
    if not caminho_xlsx.exists():
        return mapa
    wb = openpyxl.load_workbook(caminho_xlsx, data_only=True)
    linhas = list(wb.active.iter_rows(values_only=True))
    if not linhas:
        return mapa
    cabecalho = [limpar_texto(c).lower() for c in linhas[0]]
    idx_doc = next((i for i, c in enumerate(cabecalho) if "cnpj" in c or "doc" in c), 0)
    idx_cat = next((i for i, c in enumerate(cabecalho) if "categ" in c), -1)
    for row in linhas[1:]:
        if idx_doc >= len(row):
            continue
        doc_digits = re.sub(r"\D", "", limpar_texto(row[idx_doc]))
        categoria = limpar_texto(row[idx_cat]) if 0 <= idx_cat < len(row) else ""
        if doc_digits:
            mapa[doc_digits] = categoria
    return mapa


def avaliar_linha_lote(
    linha: dict[str, str],
    categorias_por_cnpj: dict[str, str],
    limite_alcada: float,
    limite_marketing: float,
) -> tuple[dict[str, str], bool]:
    id_pag = limpar_texto(linha.get("id_pagamento") or linha.get("id"))
    cnpj_raw = limpar_texto(linha.get("cnpj_fornecedor") or linha.get("cnpj"))
    valor = normalizar_valor(linha.get("valor"))
    vencimento = normalizar_data(linha.get("vencimento"))

    if valor is None or valor <= 0:
        return (
            {"id_pagamento": id_pag, "cnpj": "", "valor": "", "vencimento": "", "status": "ERRO_CRITICO"},
            True,
        )

    valor_fmt = f"{valor:.2f}"
    if not validar_cnpj(cnpj_raw):
        return (
            {"id_pagamento": id_pag, "cnpj": cnpj_raw, "valor": valor_fmt, "vencimento": vencimento, "status": "REJEITADO_CADASTRO"},
            False,
        )

    cnpj_fmt = formatar_cnpj(cnpj_raw)
    cnpj_digits = re.sub(r"\D", "", cnpj_fmt)

    if valor > limite_alcada:
        status = "AUDITORIA"
    elif categorias_por_cnpj.get(cnpj_digits, "").lower() == "marketing" and valor > limite_marketing:
        status = "AUDITORIA"
    else:
        status = "APROVADO"

    return (
        {"id_pagamento": id_pag, "cnpj": cnpj_fmt, "valor": valor_fmt, "vencimento": vencimento, "status": status},
        False,
    )


def processar_lotes(cfg: Settings, logger: logging.Logger) -> list[dict[str, str]]:
    dir_lotes = cfg.DIR_DADOS / "lotes"
    arquivos = [dir_lotes / f"lote_0{i}.csv" for i in (1, 2, 3)]
    categorias = carregar_categorias_fornecedores(cfg.DIR_DADOS / "fornecedores.xlsx")
    resultados: list[dict[str, str]] = []

    for caminho in arquivos:
        nome_lote = caminho.stem
        try:
            with open(caminho, "r", encoding="utf-8-sig", newline="") as f:
                linhas = list(csv.DictReader(f, delimiter=";"))

            for idx, row in enumerate(linhas):
                linha_limpa = {limpar_texto(k): limpar_texto(v) for k, v in row.items() if k}
                avaliado, quebrar = avaliar_linha_lote(
                    linha_limpa, categorias, cfg.LIMITE_ALCADA, cfg.LIMITE_MARKETING
                )
                registro = {"lote": nome_lote, **avaliado}
                resultados.append(registro)

                if registro["status"] in ("AUDITORIA", "REJEITADO_CADASTRO"):
                    logger.warning(f"[{nome_lote}] {registro['id_pagamento']} -> {registro['status']}")
                else:
                    logger.info(f"[{nome_lote}] {registro['id_pagamento']} -> {registro['status']}")

                if quebrar:
                    for row_restante in linhas[idx + 1 :]:
                        linha_rest = {limpar_texto(k): limpar_texto(v) for k, v in row_restante.items() if k}
                        reg_nao_proc = {
                            "lote": nome_lote,
                            "id_pagamento": limpar_texto(linha_rest.get("id_pagamento") or linha_rest.get("id")),
                            "cnpj": "",
                            "valor": "",
                            "vencimento": "",
                            "status": "NAO_PROCESSADO",
                        }
                        resultados.append(reg_nao_proc)
                        logger.info(f"[{nome_lote}] {reg_nao_proc['id_pagamento']} -> NAO_PROCESSADO")
                    break
        except Exception as exc:
            logger.error(f"Erro ao ler arquivo de lote {caminho}: {exc}")
        finally:
            logger.info(f"Fim da tentativa de processamento do lote {nome_lote}.")

    saida_csv = cfg.DIR_SAIDA / "lote_resultado.csv"
    with open(saida_csv, "w", encoding="utf-8", newline="") as f:
        escritor = csv.DictWriter(f, fieldnames=["lote", "id_pagamento", "cnpj", "valor", "vencimento", "status"])
        escritor.writeheader()
        escritor.writerows(resultados)

    logger.info(f"Arquivo gerado: {saida_csv} ({len(resultados)} registros).")
    return resultados
