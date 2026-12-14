"""Módulo de extração de faturas PDF, cotações assíncronas e relatório Excel (Aulas 11 e 13)."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx
import openpyxl
from pypdf import PdfReader

from config.settings import Settings
from modules.logger import mask_email
from modules.lote import formatar_cnpj, normalizar_data

CAMPOS_OBRIGATORIOS = (
    "numero",
    "documento",
    "emissao",
    "vencimento",
    "valor_original",
    "email_contato",
)

ABAS_COLUNAS = {
    "faturas": (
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
    ),
    "pendencias": ("arquivo", "motivo"),
    "resumo_fornecedor": ("razao_social", "qtd_faturas", "total_brl"),
    "anomalias": ("arquivo", "tipo", "detalhe"),
}

_RE_NUMERO = re.compile(
    r"(?:Numero|Doc\s+No\.?|Invoice\s+number)\s*:?\s*(NF-\d{4}-\d{4})\b|\b(NF-\d{4}-\d{4})\b",
    re.IGNORECASE,
)
_RE_DOCUMENTO = re.compile(
    r"(?:CNPJ|Supplier\s+ID|Tax\s+ID)\s*:?\s*(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{14}|\d{9})\b"
    r"|(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})",
    re.IGNORECASE,
)
_RE_EMISSAO = re.compile(
    r"(?:Emissao|Issue\s+date|Date)\s*:?\s*(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\b",
    re.IGNORECASE,
)
_RE_VENCIMENTO = re.compile(
    r"(?:Vencimento|Due\s+date|Due)\s*:?\s*(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\b",
    re.IGNORECASE,
)
_RE_VALOR = re.compile(
    r"(?:VALOR\s+TOTAL|Total)\s*:?\s*(?:(?:R\$|USD|EUR)\s*)?([0-9][0-9.,]*)",
    re.IGNORECASE,
)
_RE_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def parse_valor_monetario_fatura(bruto: str) -> float | None:
    """Converte valor em formato BR (1.500,00) ou internacional (1,200.00 / 850.50)."""
    texto = bruto.strip()
    if not texto:
        return None

    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            # Formato brasileiro: 1.500,00
            texto = texto.replace(".", "").replace(",", ".")
        else:
            # Formato internacional: 1,200.00
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".")

    if not re.fullmatch(r"\d+(?:\.\d+)?", texto):
        return None

    return round(float(texto), 2)


def normalizar_documento_fatura(doc_raw: str) -> str | None:
    """Normaliza documento para CNPJ com máscara (14 dígitos) ou NIF estrangeiro (9 dígitos)."""
    digits = re.sub(r"\D", "", doc_raw.strip())
    if len(digits) == 14:
        return formatar_cnpj(digits)
    if len(digits) == 9:
        return digits
    return None


def extrair_campos_texto_fatura(texto: str) -> dict[str, Any]:
    """Extrai os campos da fatura usando expressões regulares nos 3 leiautes."""
    numero: str | None = None
    m_num = _RE_NUMERO.search(texto)
    if m_num:
        numero = (m_num.group(1) or m_num.group(2) or "").upper()

    documento: str | None = None
    m_doc = _RE_DOCUMENTO.search(texto)
    if m_doc:
        doc_match = m_doc.group(1) or m_doc.group(2) or ""
        documento = normalizar_documento_fatura(doc_match)

    emissao: str | None = None
    m_emi = _RE_EMISSAO.search(texto)
    if m_emi:
        emissao = normalizar_data(m_emi.group(1))

    vencimento: str | None = None
    m_ven = _RE_VENCIMENTO.search(texto)
    if m_ven:
        vencimento = normalizar_data(m_ven.group(1))

    valor_original: float | None = None
    m_val = _RE_VALOR.search(texto)
    if m_val:
        valor_original = parse_valor_monetario_fatura(m_val.group(1))

    email_contato: str | None = None
    m_mail = _RE_EMAIL.search(texto)
    if m_mail:
        email_contato = m_mail.group(0).strip()

    return {
        "numero": numero,
        "documento": documento,
        "emissao": emissao,
        "vencimento": vencimento,
        "valor_original": valor_original,
        "email_contato": email_contato,
    }


def ler_texto_pdf(pdf_path: Path) -> str:
    """Lê e concatena o texto de todas as páginas de um arquivo PDF."""
    with open(pdf_path, "rb") as fh:
        reader = PdfReader(fh)
        textos = [(page.extract_text() or "") for page in reader.pages]
    return "\n".join(textos).strip()


def carregar_cadastro_fornecedores(planilha_path: Path) -> dict[str, dict[str, str]]:
    """Carrega mapa {documento_digitos: {razao_social, categoria, moeda}} de fornecedores.xlsx."""
    wb = openpyxl.load_workbook(planilha_path, read_only=True, data_only=True)
    try:
        ws = wb.active
        rows = ws.iter_rows(values_only=True)
        header_raw = next(rows, None)
        if not header_raw:
            return {}

        headers = [str(c).strip().lower() if c is not None else "" for c in header_raw]
        idx = {
            col: headers.index(col)
            for col in ("documento", "razao_social", "categoria", "moeda")
        }

        cadastro: dict[str, dict[str, str]] = {}
        for row in rows:
            if row is None or len(row) <= max(idx.values()):
                continue
            doc_raw = row[idx["documento"]]
            if doc_raw is None:
                continue
            digits = re.sub(r"\D", "", str(doc_raw).strip())
            if not digits:
                continue
            cadastro[digits] = {
                "razao_social": str(row[idx["razao_social"]] or "").strip(),
                "categoria": str(row[idx["categoria"]] or "").strip(),
                "moeda": str(row[idx["moeda"]] or "BRL").strip().upper(),
            }
        return cadastro
    finally:
        wb.close()


async def _buscar_uma_cotacao(
    client: httpx.AsyncClient,
    base_url: str,
    moeda: str,
) -> tuple[str, float]:
    """Consulta GET /api/cotacao/<MOEDA>-BRL no formato AwesomeAPI."""
    url = urljoin(base_url.rstrip("/") + "/", f"{moeda}-BRL")
    resp = await client.get(url)
    if resp.status_code != 200:
        raise httpx.HTTPStatusError(
            f"Erro HTTP {resp.status_code} ao consultar cotação de {moeda}",
            request=resp.request,
            response=resp,
        )
    payload = resp.json()
    chave = f"{moeda}BRL"
    if chave not in payload or "bid" not in payload[chave]:
        raise ValueError(f"Resposta inesperada da API de cotação para {moeda}: {payload!r}")
    return moeda, float(payload[chave]["bid"])


async def buscar_cotacoes_async(
    base_url: str,
    moedas: list[str],
    timeout: float,
    logger: logging.Logger,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, float]:
    """Busca cotações estrangeiras em paralelo com asyncio.gather."""
    cotacoes: dict[str, float] = {"BRL": 1.0}
    alvo = sorted({m.upper() for m in moedas if m and m.upper() != "BRL"})
    if not alvo:
        return cotacoes

    inicio = time.perf_counter()
    async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
        pares = await asyncio.gather(
            *[_buscar_uma_cotacao(client, base_url, moeda) for moeda in alvo]
        )
    duracao = time.perf_counter() - inicio

    for moeda, bid in pares:
        cotacoes[moeda] = bid

    logger.info(
        "Cotações %s obtidas em paralelo em %.2fs: %s",
        ", ".join(alvo),
        duracao,
        {m: cotacoes[m] for m in alvo},
    )
    return cotacoes


def detectar_anomalias(
    faturas: list[dict[str, Any]],
    limite_alcada: float,
) -> list[dict[str, str]]:
    """Identifica NUMERO_DUPLICADO, VENCIMENTO_ANTES_EMISSAO e VALOR_ACIMA_ALCADA."""
    contagem_numeros: dict[str, int] = {}
    for fat in faturas:
        num = fat["numero"]
        contagem_numeros[num] = contagem_numeros.get(num, 0) + 1

    anomalias: list[dict[str, str]] = []
    for fat in faturas:
        arquivo = fat["arquivo"]
        numero = fat["numero"]

        if contagem_numeros.get(numero, 0) > 1:
            anomalias.append(
                {
                    "arquivo": arquivo,
                    "tipo": "NUMERO_DUPLICADO",
                    "detalhe": f"Número {numero} repetido em {contagem_numeros[numero]} faturas.",
                }
            )

        dt_emi = datetime.strptime(fat["emissao"], "%d/%m/%Y")
        dt_ven = datetime.strptime(fat["vencimento"], "%d/%m/%Y")
        if dt_ven < dt_emi:
            anomalias.append(
                {
                    "arquivo": arquivo,
                    "tipo": "VENCIMENTO_ANTES_EMISSAO",
                    "detalhe": f"Vencimento ({fat['vencimento']}) anterior à emissão ({fat['emissao']}).",
                }
            )

        if float(fat["valor_brl"]) > limite_alcada:
            anomalias.append(
                {
                    "arquivo": arquivo,
                    "tipo": "VALOR_ACIMA_ALCADA",
                    "detalhe": f"Valor BRL {fat['valor_brl']:.2f} excede alçada de {limite_alcada:.2f}.",
                }
            )

    anomalias.sort(key=lambda item: (item["arquivo"], item["tipo"]))
    return anomalias


def gerar_resumo_fornecedor(faturas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Agrupa faturas por razão social ordenado por total_brl decrescente."""
    agrupado: dict[str, dict[str, Any]] = {}
    for fat in faturas:
        razao = fat["razao_social"]
        entry = agrupado.setdefault(
            razao,
            {"razao_social": razao, "qtd_faturas": 0, "total_brl": 0.0},
        )
        entry["qtd_faturas"] += 1
        entry["total_brl"] = round(entry["total_brl"] + float(fat["valor_brl"]), 2)

    resumo = list(agrupado.values())
    resumo.sort(key=lambda item: (-item["total_brl"], item["razao_social"]))
    return resumo


def salvar_relatorio_excel(
    saida_path: Path,
    faturas: list[dict[str, Any]],
    pendencias: list[dict[str, str]],
    resumo_fornecedor: list[dict[str, Any]],
    anomalias: list[dict[str, str]],
) -> Path:
    """Grava relatorio_faturas.xlsx com as 4 abas e ordenações obrigatórias."""
    saida_path.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    primeira = wb.active

    dados_por_aba: dict[str, list[dict[str, Any]]] = {
        "faturas": faturas,
        "pendencias": pendencias,
        "resumo_fornecedor": resumo_fornecedor,
        "anomalias": anomalias,
    }

    for idx, (aba_nome, colunas) in enumerate(ABAS_COLUNAS.items()):
        ws = primeira if idx == 0 else wb.create_sheet(title=aba_nome)
        ws.title = aba_nome
        ws.append(list(colunas))
        for item in dados_por_aba[aba_nome]:
            ws.append([item[col] for col in colunas])

        if aba_nome == "faturas":
            for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
                row[8].number_format = "0.00"   # valor_original
                row[10].number_format = "0.00"  # valor_brl
        elif aba_nome == "resumo_fornecedor":
            for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
                row[2].number_format = "0.00"   # total_brl

    wb.save(saida_path)
    wb.close()
    return saida_path


def processar_faturas(
    faturas_dir: Path,
    fornecedores_path: Path,
    saida_path: Path,
    settings: Settings,
    logger: logging.Logger,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Executa o fluxo completo de leitura dos PDFs, cotações e criação do Excel."""
    cadastro = carregar_cadastro_fornecedores(fornecedores_path)
    pdfs = sorted(faturas_dir.glob("*.pdf"))

    preliminares: list[dict[str, Any]] = []
    pendencias: list[dict[str, str]] = []

    for pdf_path in pdfs:
        arquivo = pdf_path.name
        try:
            texto = ler_texto_pdf(pdf_path)
            if not texto:
                raise ValueError("PDF sem texto extraível")
        except Exception as exc:  # noqa: BLE001
            logger.error("PDF ilegível (%s): %s", arquivo, exc)
            pendencias.append({"arquivo": arquivo, "motivo": "ARQUIVO_ILEGIVEL"})
            continue

        campos = extrair_campos_texto_fatura(texto)
        campo_faltante = next((c for c in CAMPOS_OBRIGATORIOS if campos.get(c) is None), None)
        if campo_faltante is not None:
            motivo = f"CAMPO_AUSENTE:{campo_faltante}"
            logger.warning("Fatura %s enviada para pendências: %s", arquivo, motivo)
            pendencias.append({"arquivo": arquivo, "motivo": motivo})
            continue

        doc_digits = re.sub(r"\D", "", str(campos["documento"]))
        fornecedor = cadastro.get(doc_digits)
        if fornecedor is None:
            logger.warning("Fatura %s enviada para pendências: FORNECEDOR_NAO_CADASTRADO", arquivo)
            pendencias.append({"arquivo": arquivo, "motivo": "FORNECEDOR_NAO_CADASTRADO"})
            continue

        logger.info(
            "Fatura %s extraída: %s | %s | contato=%s",
            arquivo,
            campos["numero"],
            fornecedor["razao_social"],
            mask_email(str(campos["email_contato"])),
        )
        preliminares.append(
            {
                "arquivo": arquivo,
                "numero": campos["numero"],
                "documento": campos["documento"],
                "razao_social": fornecedor["razao_social"],
                "categoria": fornecedor["categoria"],
                "emissao": campos["emissao"],
                "vencimento": campos["vencimento"],
                "moeda": fornecedor["moeda"],
                "valor_original": campos["valor_original"],
                "email_contato": campos["email_contato"],
            }
        )

    moedas_estrangeiras = [item["moeda"] for item in preliminares if item["moeda"] != "BRL"]
    cotacoes = asyncio.run(
        buscar_cotacoes_async(
            settings.cota,
            moedas_estrangeiras,
            settings.TIMEOUT_SEGUNDOS,
            logger,
            transport=transport,
        )
    )

    faturas: list[dict[str, Any]] = []
    for item in preliminares:
        moeda = item["moeda"]
        cotacao = float(cotacoes[moeda])
        valor_brl = round(float(item["valor_original"]) * cotacao, 2)
        faturas.append(
            {
                **item,
                "cotacao": cotacao if moeda != "BRL" else 1,
                "valor_brl": valor_brl,
            }
        )

    faturas.sort(key=lambda item: item["numero"])
    pendencias.sort(key=lambda item: item["arquivo"])
    resumo_fornecedor = gerar_resumo_fornecedor(faturas)
    anomalias = detectar_anomalias(faturas, settings.LIMITE_ALCADA)

    salvar_relatorio_excel(saida_path, faturas, pendencias, resumo_fornecedor, anomalias)

    logger.info(
        "Relatório de faturas salvo em %s: faturas=%d, pendencias=%d, anomalias=%d",
        saida_path.name,
        len(faturas),
        len(pendencias),
        len(anomalias),
    )
    return {
        "arquivo_saida": str(saida_path),
        "qtd_faturas": len(faturas),
        "qtd_pendencias": len(pendencias),
        "qtd_anomalias": len(anomalias),
        "qtd_fornecedores": len(resumo_fornecedor),
    }


def executar_faturas(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Lê todos os PDFs de dados/faturas e gera robo/saida/relatorio_faturas.xlsx."""
    return processar_faturas(
        settings.DADOS_DIR / "faturas",
        settings.DADOS_DIR / "fornecedores.xlsx",
        settings.SAIDA_DIR / "relatorio_faturas.xlsx",
        settings,
        logger,
    )
