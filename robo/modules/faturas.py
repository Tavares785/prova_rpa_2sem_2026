import asyncio
import logging
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import httpx
import pandas as pd
from pypdf import PdfReader

from config.settings import Config
from modules.logger import mascarar_email
from modules.lote import formatar_cnpj, limpar_digitos, normalizar_data


async def _buscar_moeda(client: httpx.AsyncClient, url_base: str, moeda: str) -> tuple[str, float]:
    resp = await client.get(f"{url_base}/{moeda}-BRL")
    resp.raise_for_status()
    dados = resp.json()
    chave = f"{moeda}BRL"
    return moeda, float(dados[chave]["bid"])


async def buscar_cotacoes_paralelo(cfg: Config, logger: logging.Logger) -> dict[str, float]:
    inicio = time.perf_counter()
    async with httpx.AsyncClient(timeout=cfg.timeout_segundos) as client:
        res = await asyncio.gather(
            _buscar_moeda(client, cfg.api_cotacao_url, "USD"),
            _buscar_moeda(client, cfg.api_cotacao_url, "EUR"),
        )
    duracao = time.perf_counter() - inicio
    logger.info("Cotações USD/EUR obtidas em paralelo em %.2fs", duracao)
    cotacoes = {"BRL": 1.0}
    cotacoes.update(dict(res))
    return cotacoes


def extrair_campos_pdf(texto: str) -> dict[str, str | float | None]:
    numero = re.search(r"NF-\d{4}-\d{4}", texto)

    # Prioridade: CNPJ formatado -> 14 dígitos -> 9 dígitos (evita pegar 9 dígitos antes do CNPJ)
    doc = (
        re.search(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", texto)
        or re.search(r"(?:CNPJ|CPF|Tax\s*ID|Documento|Doc\.?)\s*[:\-]?\s*(\d{14}|\d{9})\b", texto, re.IGNORECASE)
        or re.search(r"\b\d{14}\b", texto)
        or re.search(r"\b\d{9}\b", texto)
    )
    doc_raw = doc.group(1) if (doc and doc.lastindex) else (doc.group(0) if doc else None)

    # Datas por rótulo (PT/EN), com fallback para 1ª e 2ª data do texto
    emissao_m = re.search(
        r"(?:Data\s+de\s+Emiss[ãa]o|Emiss[ãa]o|Issue\s*Date|Invoice\s*Date)\s*[:\-]?\s*(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})",
        texto,
        re.IGNORECASE,
    )
    vencimento_m = re.search(
        r"(?:Data\s+de\s+Vencimento|Vencimento|Due\s*Date)\s*[:\-]?\s*(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})",
        texto,
        re.IGNORECASE,
    )
    datas = re.findall(r"\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2}", texto)
    emissao_raw = emissao_m.group(1) if emissao_m else (datas[0] if len(datas) >= 1 else None)
    vencimento_raw = vencimento_m.group(1) if vencimento_m else (datas[1] if len(datas) >= 2 else None)

    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", texto)

    # Valor por rótulo de Total, com fallback para o último valor monetário encontrado
    valor_m = re.search(
        r"(?:Valor\s+Total|Total\s+a\s+Pagar|Total\s+Geral|Amount\s+Due|Grand\s+Total|Total)\s*[:\-]?\s*(?:R\$|US\$|USD|EUR|€)?\s*([0-9][0-9.,]*)",
        texto,
        re.IGNORECASE,
    )
    if not valor_m:
        todos_valores = re.findall(r"(?:R\$|US\$|USD|EUR|€)\s*([0-9][0-9.,]*)", texto, re.IGNORECASE)
        valor_str = todos_valores[-1] if todos_valores else None
    else:
        valor_str = valor_m.group(1)

    valor_float = None
    if valor_str:
        v = valor_str.rstrip(".,")
        if "," in v and "." in v:
            v = v.replace(".", "").replace(",", ".") if v.rfind(",") > v.rfind(".") else v.replace(",", "")
        elif "," in v:
            v = v.replace(",", ".")
        valor_float = round(float(v), 2)

    return {
        "numero": numero.group(0) if numero else None,
        "documento": limpar_digitos(doc_raw) if doc_raw else None,
        "emissao": normalizar_data(emissao_raw) if emissao_raw else None,
        "vencimento": normalizar_data(vencimento_raw) if vencimento_raw else None,
        "valor_original": valor_float,
        "email_contato": email.group(0) if email else None,
    }


def executar_faturas(cfg: Config, logger: logging.Logger) -> Path:
    cotacoes = asyncio.run(buscar_cotacoes_paralelo(cfg, logger))
    forn_df = pd.read_excel(cfg.dados_dir / "fornecedores.xlsx", dtype=str)
    fornecedores = {
        limpar_digitos(str(r.get("documento", r.get("cnpj", "")))): r.to_dict()
        for _, r in forn_df.iterrows()
    }

    faturas: list[dict] = []
    pendencias: list[dict] = []

    for pdf_path in sorted((cfg.dados_dir / "faturas").glob("*.pdf")):
        try:
            reader = PdfReader(pdf_path)
            texto = "\n".join(p.extract_text() or "" for p in reader.pages)
        except Exception:
            pendencias.append({"arquivo": pdf_path.name, "motivo": "ARQUIVO_ILEGIVEL"})
            continue

        dados = extrair_campos_pdf(texto)
        faltante = next((k for k, v in dados.items() if v is None), None)
        if faltante:
            pendencias.append({"arquivo": pdf_path.name, "motivo": f"CAMPO_AUSENTE:{faltante}"})
            continue

        doc_dig = str(dados["documento"])
        if doc_dig not in fornecedores:
            pendencias.append({"arquivo": pdf_path.name, "motivo": "FORNECEDOR_NAO_CADASTRADO"})
            continue

        forn = fornecedores[doc_dig]
        moeda = str(forn["moeda"]).strip().upper()
        cot = cotacoes.get(moeda, 1.0)
        val_brl = round(float(dados["valor_original"]) * cot, 2)
        doc_fmt = formatar_cnpj(doc_dig) if len(doc_dig) == 14 else doc_dig

        logger.info("Fatura %s lida (%s)", dados["numero"], mascarar_email(str(dados["email_contato"])))
        faturas.append(
            {
                "arquivo": pdf_path.name,
                "numero": dados["numero"],
                "documento": doc_fmt,
                "razao_social": forn["razao_social"],
                "categoria": forn["categoria"],
                "emissao": dados["emissao"],
                "vencimento": dados["vencimento"],
                "moeda": moeda,
                "valor_original": dados["valor_original"],
                "cotacao": cot,
                "valor_brl": val_brl,
                "email_contato": dados["email_contato"],
            }
        )

    anomalias: list[dict] = []
    contagem_num = Counter(f["numero"] for f in faturas)
    for f in faturas:
        if contagem_num[f["numero"]] > 1:
            anomalias.append(
                {"arquivo": f["arquivo"], "tipo": "NUMERO_DUPLICADO", "detalhe": f"Número {f['numero']} repetido"}
            )
        dt_e = datetime.strptime(f["emissao"], "%d/%m/%Y")
        dt_v = datetime.strptime(f["vencimento"], "%d/%m/%Y")
        if dt_v < dt_e:
            anomalias.append(
                {
                    "arquivo": f["arquivo"],
                    "tipo": "VENCIMENTO_ANTES_EMISSAO",
                    "detalhe": f"{f['vencimento']} < {f['emissao']}",
                }
            )
        if f["valor_brl"] > cfg.limite_alcada:
            anomalias.append(
                {"arquivo": f["arquivo"], "tipo": "VALOR_ACIMA_ALCADA", "detalhe": f"R$ {f['valor_brl']:.2f}"}
            )

    df_fat = (
        pd.DataFrame(faturas).sort_values("numero")
        if faturas
        else pd.DataFrame(
            columns=[
                "arquivo",
                "numero",
                "documento",
                "razao_social",
                "categoria",
                "emissao",
                "vencimento",
                "moeda",
                "valor_original",
                "cotacao",
                "valor_brl",
                "email_contato",
            ]
        )
    )
    df_pend = pd.DataFrame(pendencias).sort_values("arquivo") if pendencias else pd.DataFrame(columns=["arquivo", "motivo"])
    df_anom = (
        pd.DataFrame(anomalias).sort_values(["arquivo", "tipo"])
        if anomalias
        else pd.DataFrame(columns=["arquivo", "tipo", "detalhe"])
    )
    df_res = (
        df_fat.groupby("razao_social", as_index=False)
        .agg(qtd_faturas=("numero", "count"), total_brl=("valor_brl", "sum"))
        .assign(total_brl=lambda d: d["total_brl"].round(2))
        .sort_values("total_brl", ascending=False)
        if not df_fat.empty
        else pd.DataFrame(columns=["razao_social", "qtd_faturas", "total_brl"])
    )

    cfg.saida_dir.mkdir(parents=True, exist_ok=True)
    destino = cfg.saida_dir / "relatorio_faturas.xlsx"
    with pd.ExcelWriter(destino, engine="openpyxl") as writer:
        df_fat.to_excel(writer, sheet_name="faturas", index=False)
        df_pend.to_excel(writer, sheet_name="pendencias", index=False)
        df_res.to_excel(writer, sheet_name="resumo_fornecedor", index=False)
        df_anom.to_excel(writer, sheet_name="anomalias", index=False)

    logger.info("Relatório de faturas salvo em %s", destino)
    return destino