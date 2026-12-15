import asyncio
import logging
import re
from pathlib import Path
from typing import Any

import pdfplumber
import requests

from config.settings import Settings
from modules.lote import (
    carregar_categorias_fornecedores,
    formatar_cnpj,
    normalizar_data,
    normalizar_valor,
    validar_cnpj,
)


def _requisitar_cotacao_sync(url: str, chave: str, timeout: float) -> float:
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    dados = resp.json()
    return float(dados[chave]["bid"])


async def _buscar_cotacao(
    moeda: str,
    cfg: Settings,
    logger: logging.Logger,
) -> float:
    if moeda == "BRL":
        return 1.0
    base = cfg.API_COTACAO_URL.rstrip("/")
    if base.endswith("/USD-BRL"):
        base = base.rsplit("/", 1)[0]
    url = f"{base}/{moeda}-BRL"
    chave = f"{moeda}BRL"

    for tentativa in range(1, cfg.MAX_RETRIES + 1):
        try:
            bid = await asyncio.to_thread(_requisitar_cotacao_sync, url, chave, cfg.TIMEOUT_SEGUNDOS)
            logger.info(f"[Cotacao] {moeda}->BRL = {bid:.4f}")
            return bid
        except Exception as exc:
            logger.warning(f"[Cotacao] Erro ao consultar {moeda} (tentativa {tentativa}): {exc}")
        await asyncio.sleep(0.4 * tentativa)

    raise RuntimeError(f"Falha ao obter cotacao para moeda {moeda}")


async def _converter_moedas_lote(
    moedas: set[str], cfg: Settings, logger: logging.Logger
) -> dict[str, float]:
    cotacoes: dict[str, float] = {"BRL": 1.0}
    pendentes = [m for m in moedas if m != "BRL"]
    if not pendentes:
        return cotacoes

    resultados = await asyncio.gather(*[_buscar_cotacao(m, cfg, logger) for m in pendentes])
    for m, taxa in zip(pendentes, resultados):
        cotacoes[m] = taxa
    return cotacoes


def _extrair_campos_pdf(caminho: Path) -> dict[str, Any] | None:
    if caminho.stat().st_size < 100:
        return None
    try:
        with pdfplumber.open(caminho) as pdf:
            texto = "\n".join(page.extract_text() or "" for page in pdf.pages).strip()
    except Exception:
        return None

    if not texto:
        return None

    m_num = re.search(r"(?:Numero|Doc No\.?)\s*:?\s*(NF-\d{4}-\d+)", texto, re.IGNORECASE)
    m_emissao = re.search(r"(?:Emissao|Issue date)\s*:?\s*([0-9/\-]+)", texto, re.IGNORECASE)
    m_venc = re.search(r"(?:Vencimento|Due)\s*:?\s*([0-9/\-]+)", texto, re.IGNORECASE)
    m_forn = re.search(r"(?:Fornecedor|Supplier)\s*:?\s*(.+)", texto, re.IGNORECASE)
    m_cnpj = re.search(r"(?:CNPJ|Supplier ID)\s*:?\s*([0-9./\-]+)", texto, re.IGNORECASE)
    m_email = re.search(r"([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)", texto)
    m_val = re.search(
        r"(?:VALOR TOTAL|Total)\s*:?\s*(R\$|US\$|USD|EUR|€)?\s*([0-9.,]+)",
        texto,
        re.IGNORECASE,
    )

    if not (m_num and m_cnpj and m_val):
        return None

    simbolo = (m_val.group(1) or "BRL").upper()
    if simbolo in ("US$", "USD"):
        moeda = "USD"
    elif simbolo in ("€", "EUR"):
        moeda = "EUR"
    else:
        moeda = "BRL"

    valor_orig = normalizar_valor(m_val.group(2))
    if valor_orig is None or valor_orig <= 0:
        return None

    cnpj_fmt = formatar_cnpj(m_cnpj.group(1))
    if not validar_cnpj(cnpj_fmt):
        return None

    return {
        "arquivo": caminho.name,
        "numero": m_num.group(1).strip(),
        "emissao": normalizar_data(m_emissao.group(1)) if m_emissao else "",
        "vencimento": normalizar_data(m_venc.group(1)) if m_venc else "",
        "razao_social": m_forn.group(1).strip() if m_forn else "",
        "documento": cnpj_fmt,
        "email_contato": m_email.group(1).strip() if m_email else "",
        "moeda": moeda,
        "valor_original": valor_orig,
    }


def processar_faturas(
    cfg: Settings, logger: logging.Logger
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    pasta_faturas = cfg.DIR_DADOS / "faturas"
    categorias = carregar_categorias_fornecedores(cfg.DIR_DADOS / "fornecedores.xlsx")

    extraidas: list[dict[str, Any]] = []
    rejeitadas: list[dict[str, Any]] = []
    numeros_vistos: set[str] = set()

    for pdf_path in sorted(pasta_faturas.glob("*.pdf")):
        dados = _extrair_campos_pdf(pdf_path)
        if not dados:
            logger.warning(f"[Faturas] PDF ignorado/invalido ou corrompido: {pdf_path.name}")
            rejeitadas.append({"arquivo": pdf_path.name, "motivo": "PDF_CORROMPIDO_OU_INVALIDO"})
            continue

        num = dados["numero"]
        if num in numeros_vistos:
            logger.warning(f"[Faturas] Fatura duplicada ignorada: {num} ({pdf_path.name})")
            rejeitadas.append({"arquivo": pdf_path.name, "numero": num, "motivo": "DUPLICADA"})
            continue
        numeros_vistos.add(num)

        cat = categorias.get(dados["documento"], "OPERACOES").upper()
        dados["categoria"] = cat
        dados["centro_custo"] = cat
        extraidas.append(dados)

    moedas_presentes = {item["moeda"] for item in extraidas}
    cotacoes = asyncio.run(_converter_moedas_lote(moedas_presentes, cfg, logger))

    validas: list[dict[str, Any]] = []
    for item in extraidas:
        taxa = cotacoes.get(item["moeda"], 1.0)
        valor_brl = round(item["valor_original"] * taxa, 2)
        item["taxa_cambio"] = taxa
        item["valor_brl"] = valor_brl

        limite = cfg.LIMITE_MARKETING if item["categoria"] == "MARKETING" else cfg.LIMITE_ALCADA
        if valor_brl > limite:
            logger.warning(
                f"[Faturas] {item['numero']} excede alcada ({valor_brl:.2f} > {limite:.2f}) - retida para revisao."
            )
            rejeitadas.append({**item, "motivo": f"ACIMA_ALCADA ({valor_brl:.2f} > {limite:.2f})"})
            continue

        validas.append(item)

    logger.info(f"[Faturas] Validacao concluida: {len(validas)} validas, {len(rejeitadas)} rejeitadas/retidas.")
    return validas, rejeitadas
