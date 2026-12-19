import logging
import re
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

import pandas as pd
import requests
from pypdf import PdfReader

from robo.config import settings


logger = logging.getLogger(__name__)

PASTA_FATURAS = settings.FATURAS_DIR
ARQUIVO_FORNECEDORES = settings.FORNECEDORES_FILE
ARQUIVO_SAIDA = settings.SAIDA_DIR / "relatorio_faturas.xlsx"

COLUNAS_FATURAS = [
    "arquivo", "numero", "documento", "razao_social",
    "categoria", "emissao", "vencimento", "moeda",
    "valor_original", "cotacao", "valor_brl", "email_contato",
]

COLUNAS_PENDENCIAS = ["arquivo", "motivo"]
COLUNAS_RESUMO = ["razao_social", "qtd_faturas", "total_brl"]
COLUNAS_ANOMALIAS = ["arquivo", "tipo", "detalhe"]


def normalizar_documento(documento: str) -> str:
    return re.sub(r"\D", "", str(documento))


def formatar_documento(documento: str) -> str:
    documento = normalizar_documento(documento)

    if len(documento) == 14:
        return (
            f"{documento[:2]}.{documento[2:5]}."
            f"{documento[5:8]}/{documento[8:12]}-"
            f"{documento[12:]}"
        )

    return documento


def normalizar_data(data: str) -> str | None:
    data = data.strip()

    for formato in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(data, formato).strftime("%d/%m/%Y")
        except ValueError:
            continue

    return None


def converter_valor(valor: str) -> Decimal:
    valor = valor.strip()
    valor = re.sub(r"[^\d,.-]", "", valor)

    if not valor:
        raise ValueError("Valor vazio")

    if "," in valor and "." in valor:
        if valor.rfind(",") > valor.rfind("."):
            valor = valor.replace(".", "").replace(",", ".")
        else:
            valor = valor.replace(",", "")
    elif "," in valor:
        valor = valor.replace(",", ".")

    try:
        resultado = Decimal(valor)
    except InvalidOperation as erro:
        raise ValueError("Valor inválido") from erro

    if not resultado.is_finite():
        raise ValueError("Valor não finito")

    return resultado


def extrair_campo(texto: str, padrao: str) -> str | None:
    resultado = re.search(
        padrao,
        texto,
        flags=re.IGNORECASE | re.MULTILINE,
    )

    return resultado.group(1).strip() if resultado else None


def extrair_dados(texto: str) -> dict:
    numero = extrair_campo(
        texto,
        r"(?:Numero|Doc\s*No\.?|Invoice\s+number)"
        r"\s*:?\s*(NF-\d{4}-\d{4})",
    )

    documento = extrair_campo(
        texto,
        r"(?:CNPJ|Supplier\s+ID|Tax\s+ID)"
        r"\s*:?\s*([0-9./-]{9,20})",
    )

    emissao = extrair_campo(
        texto,
        r"(?:Emissao|Issue\s+date|(?<!Due\s)Date)"
        r"\s*:?\s*(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})",
    )

    vencimento = extrair_campo(
        texto,
        r"(?:Vencimento|Due(?:\s+date)?)"
        r"\s*:?\s*(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})",
    )

    email = extrair_campo(
        texto,
        r"([\w.+-]+@[\w.-]+\.[A-Za-z]{2,})",
    )

    valor_encontrado = re.search(
        r"(?:VALOR\s+TOTAL|TOTAL)\s*:\s*"
        r"(?:(?:R\$|USD|EUR)\s*)?"
        r"([0-9][0-9.,]*)",
        texto,
        flags=re.IGNORECASE,
    )

    valor = valor_encontrado.group(1) if valor_encontrado else None

    return {
        "numero": numero,
        "documento": normalizar_documento(documento) if documento else None,
        "emissao": normalizar_data(emissao) if emissao else None,
        "vencimento": normalizar_data(vencimento) if vencimento else None,
        "valor_original": converter_valor(valor) if valor else None,
        "email_contato": email,
    }


def carregar_fornecedores() -> dict:
    tabela = pd.read_excel(
        ARQUIVO_FORNECEDORES,
        dtype={"documento": str},
    )

    obrigatorias = {
        "documento", "razao_social", "categoria", "moeda", "email",
    }

    if not obrigatorias.issubset(tabela.columns):
        raise ValueError(
            "A planilha de fornecedores não possui todas as colunas necessárias"
        )

    fornecedores = {}

    for _, linha in tabela.iterrows():
        documento = normalizar_documento(linha["documento"])

        if not documento:
            continue

        fornecedores[documento] = {
            "razao_social": str(linha["razao_social"]).strip(),
            "categoria": str(linha["categoria"]).strip(),
            "moeda": str(linha["moeda"]).strip().upper(),
            "email": str(linha["email"]).strip(),
        }

    return fornecedores


def obter_cotacao(moeda: str, sessao: requests.Session) -> Decimal:
    url = f"{settings.PORTAL_URL}/api/cotacao/{moeda}-BRL"

    resposta = sessao.get(
        url,
        timeout=settings.TIMEOUT_SEGUNDOS,
    )
    resposta.raise_for_status()

    dados = resposta.json()
    cotacao = dados.get(f"{moeda}BRL", {}).get("bid")

    if cotacao is None:
        raise ValueError(f"Cotação {moeda}-BRL não encontrada")

    resultado = Decimal(str(cotacao))

    if not resultado.is_finite() or resultado <= 0:
        raise ValueError(f"Cotação inválida para {moeda}")

    return resultado


def adicionar_pendencia(
    pendencias: list,
    arquivo: str,
    motivo: str,
) -> None:
    pendencias.append({
        "arquivo": arquivo,
        "motivo": motivo,
    })

    logger.warning(
        "Fatura enviada para pendências: %s - %s",
        arquivo,
        motivo,
    )


def processar_arquivo(
    caminho: Path,
    fornecedores: dict,
    pendencias: list,
) -> dict | None:
    try:
        leitor = PdfReader(str(caminho))

        if leitor.is_encrypted:
            adicionar_pendencia(
                pendencias, caminho.name, "ARQUIVO_ILEGIVEL"
            )
            return None

        texto = "\n".join(
            pagina.extract_text() or ""
            for pagina in leitor.pages
        )

    except Exception:
        adicionar_pendencia(
            pendencias, caminho.name, "ARQUIVO_ILEGIVEL"
        )
        return None

    try:
        dados = extrair_dados(texto)
    except (ValueError, InvalidOperation):
        dados = {
            "numero": None,
            "documento": None,
            "emissao": None,
            "vencimento": None,
            "valor_original": None,
            "email_contato": None,
        }

    campos_obrigatorios = [
        "numero",
        "documento",
        "emissao",
        "vencimento",
        "valor_original",
        "email_contato",
    ]

    for campo in campos_obrigatorios:
        if dados.get(campo) is None:
            adicionar_pendencia(
                pendencias,
                caminho.name,
                f"CAMPO_AUSENTE:{campo}",
            )
            return None

    fornecedor = fornecedores.get(dados["documento"])

    if fornecedor is None:
        adicionar_pendencia(
            pendencias,
            caminho.name,
            "FORNECEDOR_NAO_CADASTRADO",
        )
        return None

    if dados["valor_original"] <= 0:
        adicionar_pendencia(
            pendencias,
            caminho.name,
            "CAMPO_AUSENTE:valor_original",
        )
        return None

    dados["documento"] = formatar_documento(dados["documento"])

    dados.update({
        "arquivo": caminho.name,
        "razao_social": fornecedor["razao_social"],
        "categoria": fornecedor["categoria"],
        "moeda": fornecedor["moeda"],
    })

    return dados


def gerar_anomalias(faturas: list) -> list:
    anomalias = []

    contagem = Counter(
        fatura["numero"] for fatura in faturas
    )

    for fatura in faturas:
        arquivo = fatura["arquivo"]

        if contagem[fatura["numero"]] > 1:
            anomalias.append({
                "arquivo": arquivo,
                "tipo": "NUMERO_DUPLICADO",
                "detalhe": (
                    f"O número {fatura['numero']} aparece "
                    "em mais de um PDF."
                ),
            })

        emissao = datetime.strptime(
            fatura["emissao"], "%d/%m/%Y"
        )

        vencimento = datetime.strptime(
            fatura["vencimento"], "%d/%m/%Y"
        )

        if vencimento < emissao:
            anomalias.append({
                "arquivo": arquivo,
                "tipo": "VENCIMENTO_ANTES_EMISSAO",
                "detalhe": "O vencimento é anterior à emissão.",
            })

        if fatura["valor_brl"] > settings.LIMITE_ALCADA:
            anomalias.append({
                "arquivo": arquivo,
                "tipo": "VALOR_ACIMA_ALCADA",
                "detalhe": (
                    f"Valor convertido de R$ "
                    f"{fatura['valor_brl']:.2f} "
                    "acima do limite de alçada."
                ),
            })

    return sorted(
        anomalias,
        key=lambda item: (item["arquivo"], item["tipo"]),
    )


def gerar_relatorio(
    faturas: list,
    pendencias: list,
    anomalias: list,
) -> None:
    settings.SAIDA_DIR.mkdir(parents=True, exist_ok=True)

    tabela_faturas = pd.DataFrame(
        faturas,
        columns=COLUNAS_FATURAS,
    ).sort_values("numero", ignore_index=True)

    tabela_pendencias = pd.DataFrame(
        pendencias,
        columns=COLUNAS_PENDENCIAS,
    ).sort_values("arquivo", ignore_index=True)

    if faturas:
        tabela_resumo = (
            tabela_faturas.groupby("razao_social", as_index=False)
            .agg(
                qtd_faturas=("numero", "count"),
                total_brl=("valor_brl", "sum"),
            )
            .sort_values(
                "total_brl",
                ascending=False,
                ignore_index=True,
            )
        )
    else:
        tabela_resumo = pd.DataFrame(columns=COLUNAS_RESUMO)

    tabela_anomalias = pd.DataFrame(
        anomalias,
        columns=COLUNAS_ANOMALIAS,
    ).sort_values(
        ["arquivo", "tipo"],
        ignore_index=True,
    )

    with pd.ExcelWriter(
        ARQUIVO_SAIDA,
        engine="openpyxl",
    ) as escritor:
        tabela_faturas.to_excel(
            escritor, sheet_name="faturas", index=False
        )

        tabela_pendencias.to_excel(
            escritor, sheet_name="pendencias", index=False
        )

        tabela_resumo.to_excel(
            escritor, sheet_name="resumo_fornecedor", index=False
        )

        tabela_anomalias.to_excel(
            escritor, sheet_name="anomalias", index=False
        )


def processar_faturas() -> bool:
    sessao = requests.Session()

    try:
        fornecedores = carregar_fornecedores()
        faturas = []
        pendencias = []

        arquivos = sorted(PASTA_FATURAS.glob("*.pdf"))

        if not arquivos:
            logger.warning("Nenhum PDF encontrado em %s", PASTA_FATURAS)
            return False

        for caminho in arquivos:
            logger.info("Processando fatura: %s", caminho.name)

            dados = processar_arquivo(
                caminho, fornecedores, pendencias
            )

            if dados is not None:
                faturas.append(dados)

        moedas = {
            fatura["moeda"]
            for fatura in faturas
            if fatura["moeda"] != "BRL"
        }

        cotacoes = {"BRL": Decimal("1")}

        for moeda in sorted(moedas):
            cotacoes[moeda] = obter_cotacao(moeda, sessao)

        for fatura in faturas:
            moeda = fatura["moeda"]

            if moeda not in cotacoes:
                raise ValueError(f"Moeda não suportada: {moeda}")

            cotacao = cotacoes[moeda]

            valor_brl = (
                fatura["valor_original"] * cotacao
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP,
            )

            fatura["cotacao"] = float(cotacao)
            fatura["valor_original"] = float(
                fatura["valor_original"]
            )
            fatura["valor_brl"] = float(valor_brl)

        anomalias = gerar_anomalias(faturas)

        gerar_relatorio(faturas, pendencias, anomalias)

        logger.info(
            "Processamento concluído: %s fatura(s), "
            "%s pendência(s), %s anomalia(s).",
            len(faturas),
            len(pendencias),
            len(anomalias),
        )

        logger.info("Relatório salvo em %s", ARQUIVO_SAIDA)

        return True

    except (
        OSError,
        ValueError,
        KeyError,
        requests.RequestException,
        pd.errors.PandasError,
    ):
        logger.exception("Erro ao processar as faturas")
        return False

    finally:
        sessao.close()
