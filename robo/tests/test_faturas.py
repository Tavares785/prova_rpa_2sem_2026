"""Testes unitários do módulo faturas (Aulas 11 e 13), sem dependência de rede."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

import httpx
import openpyxl
import pytest

from config.settings import load_settings
from modules.faturas import (
    ABAS_COLUNAS,
    buscar_cotacoes_async,
    detectar_anomalias,
    extrair_campos_texto_fatura,
    gerar_resumo_fornecedor,
    parse_valor_monetario_fatura,
    processar_faturas,
)


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("1.500,00", 1500.00),
        ("1,200.00", 1200.00),
        ("2380.75", 2380.75),
        ("850.50", 850.50),
        ("450,9", 450.90),
        ("abc", None),
        ("", None),
    ],
)
def test_parse_valor_monetario_fatura(entrada: str, esperado: float | None) -> None:
    assert parse_valor_monetario_fatura(entrada) == esperado


def test_extrair_campos_tres_leiautes() -> None:
    leiaute_1 = """
    CONTAFACIL BPO - FATURA DE SERVICOS
    Numero: NF-2026-0101
    Emissao: 03/11/2026        Vencimento: 03/12/2026
    Fornecedor: Alfa Tecnologia Ltda
    CNPJ: 11.222.333/0001-81
    Contato: faturamento@alfatec.com.br
    VALOR TOTAL: R$ 1.500,00
    """
    c1 = extrair_campos_texto_fatura(leiaute_1)
    assert c1 == {
        "numero": "NF-2026-0101",
        "documento": "11.222.333/0001-81",
        "emissao": "03/11/2026",
        "vencimento": "03/12/2026",
        "valor_original": 1500.00,
        "email_contato": "faturamento@alfatec.com.br",
    }

    leiaute_2 = """
    FATURA / INVOICE
    Doc No. NF-2026-0102
    Supplier ID 22333444000181
    Issue date 2026-11-04
    Due 2026-12-04
    E-mail para duvidas: contas@brilholimpeza.com.br
    Total: 2380.75
    """
    c2 = extrair_campos_texto_fatura(leiaute_2)
    assert c2 == {
        "numero": "NF-2026-0102",
        "documento": "22.333.444/0001-81",
        "emissao": "04/11/2026",
        "vencimento": "04/12/2026",
        "valor_original": 2380.75,
        "email_contato": "contas@brilholimpeza.com.br",
    }

    leiaute_3 = """
    INVOICE
    Invoice number: NF-2026-0109
    From: CloudNorth Inc.
    Tax ID: 512345678
    Date: 2026-11-11   Due date: 2026-12-11
    Billing contact: billing@cloudnorth.io
    Total: USD 1,200.00
    """
    c3 = extrair_campos_texto_fatura(leiaute_3)
    assert c3 == {
        "numero": "NF-2026-0109",
        "documento": "512345678",
        "emissao": "11/11/2026",
        "vencimento": "11/12/2026",
        "valor_original": 1200.00,
        "email_contato": "billing@cloudnorth.io",
    }


def test_buscar_cotacoes_async_em_paralelo() -> None:
    chamadas: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        chamadas.append(request.url.path)
        if request.url.path.endswith("/USD-BRL"):
            return httpx.Response(200, json={"USDBRL": {"bid": "5.4321"}})
        if request.url.path.endswith("/EUR-BRL"):
            return httpx.Response(200, json={"EURBRL": {"bid": "5.9012"}})
        return httpx.Response(404, json={"erro": "not found"})

    transport = httpx.MockTransport(handler)
    cotacoes = asyncio.run(
        buscar_cotacoes_async(
            "http://localhost:8000/api/cotacao/",
            ["USD", "EUR", "BRL"],
            timeout=5.0,
            logger=logging.getLogger("test_cotacoes"),
            transport=transport,
        )
    )

    assert cotacoes == {"BRL": 1.0, "USD": 5.4321, "EUR": 5.9012}
    assert sorted(chamadas) == ["/api/cotacao/EUR-BRL", "/api/cotacao/USD-BRL"]


def test_detectar_anomalias_e_resumo_fornecedor() -> None:
    faturas = [
        {
            "arquivo": "b.pdf",
            "numero": "NF-2026-0001",
            "razao_social": "Forn B",
            "emissao": "10/11/2026",
            "vencimento": "05/11/2026",
            "valor_brl": 12000.00,
        },
        {
            "arquivo": "a.pdf",
            "numero": "NF-2026-0001",
            "razao_social": "Forn A",
            "emissao": "01/11/2026",
            "vencimento": "10/11/2026",
            "valor_brl": 500.00,
        },
    ]

    anomalias = detectar_anomalias(faturas, limite_alcada=10000.00)
    assert [(a["arquivo"], a["tipo"]) for a in anomalias] == [
        ("a.pdf", "NUMERO_DUPLICADO"),
        ("b.pdf", "NUMERO_DUPLICADO"),
        ("b.pdf", "VALOR_ACIMA_ALCADA"),
        ("b.pdf", "VENCIMENTO_ANTES_EMISSAO"),
    ]

    resumo = gerar_resumo_fornecedor(faturas)
    assert resumo == [
        {"razao_social": "Forn B", "qtd_faturas": 1, "total_brl": 12000.00},
        {"razao_social": "Forn A", "qtd_faturas": 1, "total_brl": 500.00},
    ]


def test_processar_faturas_gera_excel_quatro_abas(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    faturas_dir = tmp_path / "faturas"
    faturas_dir.mkdir()
    saida_xlsx = tmp_path / "saida" / "relatorio_faturas.xlsx"
    fornecedores_xlsx = tmp_path / "fornecedores.xlsx"

    wb_forn = openpyxl.Workbook()
    ws_forn = wb_forn.active
    ws_forn.append(["documento", "razao_social", "categoria", "email", "moeda"])
    ws_forn.append(["11.222.333/0001-81", "Alfa Tech", "Tecnologia", "a@alfa.com", "BRL"])
    ws_forn.append(["512345678", "CloudNorth", "Tecnologia", "b@cloud.io", "USD"])
    wb_forn.save(fornecedores_xlsx)

    # Um arquivo realmente corrompido + 3 arquivos simulados
    (faturas_dir / "corrompida.pdf").write_bytes(b"nao-e-um-pdf-valido")
    (faturas_dir / "f1.pdf").write_bytes(b"%PDF-fake")
    (faturas_dir / "f2.pdf").write_bytes(b"%PDF-fake")
    (faturas_dir / "f3_sem_valor.pdf").write_bytes(b"%PDF-fake")
    (faturas_dir / "f4_nao_cadastrado.pdf").write_bytes(b"%PDF-fake")

    textos = {
        "f1.pdf": (
            "Numero: NF-2026-0002\nEmissao: 01/11/2026\nVencimento: 10/11/2026\n"
            "CNPJ: 11.222.333/0001-81\nContato: a@alfa.com\nVALOR TOTAL: R$ 1.000,00"
        ),
        "f2.pdf": (
            "Invoice number: NF-2026-0001\nDate: 2026-11-05\nDue date: 2026-12-05\n"
            "Tax ID: 512345678\nBilling contact: b@cloud.io\nTotal: USD 2,000.00"
        ),
        "f3_sem_valor.pdf": (
            "Numero: NF-2026-0003\nEmissao: 01/11/2026\nVencimento: 10/11/2026\n"
            "CNPJ: 11.222.333/0001-81\nContato: a@alfa.com"
        ),
        "f4_nao_cadastrado.pdf": (
            "Numero: NF-2026-0004\nEmissao: 01/11/2026\nVencimento: 10/11/2026\n"
            "CNPJ: 99.000.111/0001-65\nContato: x@y.com\nVALOR TOTAL: R$ 500,00"
        ),
    }

    from modules import faturas as faturas_mod

    orig_ler = faturas_mod.ler_texto_pdf

    def fake_ler(pdf_path: Path) -> str:
        if pdf_path.name in textos:
            return textos[pdf_path.name]
        return orig_ler(pdf_path)

    monkeypatch.setattr("modules.faturas.ler_texto_pdf", fake_ler)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=json.dumps({"USDBRL": {"bid": "5.5000"}}))

    monkeypatch.setenv("LIMITE_ALCADA", "10000.00")
    settings = load_settings(env_path=tmp_path / ".env_none", override=True)

    resumo = processar_faturas(
        faturas_dir,
        fornecedores_xlsx,
        saida_xlsx,
        settings,
        logging.getLogger("test_processar_faturas"),
        transport=httpx.MockTransport(handler),
    )

    assert resumo["qtd_faturas"] == 2
    assert resumo["qtd_pendencias"] == 3
    assert resumo["qtd_anomalias"] == 1

    wb = openpyxl.load_workbook(saida_xlsx, data_only=True)
    assert wb.sheetnames == list(ABAS_COLUNAS.keys())

    # Aba faturas ordenada por numero
    rows_fat = list(wb["faturas"].iter_rows(values_only=True))
    assert rows_fat[0] == ABAS_COLUNAS["faturas"]
    assert [r[1] for r in rows_fat[1:]] == ["NF-2026-0001", "NF-2026-0002"]
    assert rows_fat[1][10] == 11000.00  # 2000 * 5.50

    # Aba pendencias ordenada por arquivo
    rows_pend = list(wb["pendencias"].iter_rows(values_only=True))
    assert rows_pend[1:] == [
        ("corrompida.pdf", "ARQUIVO_ILEGIVEL"),
        ("f3_sem_valor.pdf", "CAMPO_AUSENTE:valor_original"),
        ("f4_nao_cadastrado.pdf", "FORNECEDOR_NAO_CADASTRADO"),
    ]

    # Aba resumo_fornecedor ordenada por total_brl decrescente
    rows_res = list(wb["resumo_fornecedor"].iter_rows(values_only=True))
    assert rows_res[1:] == [
        ("CloudNorth", 1, 11000.00),
        ("Alfa Tech", 1, 1000.00),
    ]

    # Aba anomalias
    rows_anom = list(wb["anomalias"].iter_rows(values_only=True))
    assert len(rows_anom) == 2
    assert rows_anom[1][0] == "f2.pdf"
    assert rows_anom[1][1] == "VALOR_ACIMA_ALCADA"
    wb.close()
