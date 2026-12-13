"""Testes unitários das regras puras e resiliência da etapa lote (Aulas 02 e 04)."""

from __future__ import annotations

import csv
import logging
from pathlib import Path

import openpyxl
import pytest

from config.settings import load_settings
from modules.lote import (
    decidir_status_registro,
    executar_lote,
    ler_e_processar_arquivo_lote,
    normalizar_data,
    normalizar_valor,
    processar_linhas_lote,
    validar_cnpj,
)


@pytest.mark.parametrize(
    ("entrada", "esperado_ok", "esperado_saida"),
    [
        ("11.222.333/0001-81", True, "11.222.333/0001-81"),
        ("22333444000181", True, "22.333.444/0001-81"),
        ("  88.999.000/0001-98  ", True, "88.999.000/0001-98"),
        ("11.222.333/0001-00", False, "11.222.333/0001-00"),
        ("12.345.678/0001", False, "12.345.678/0001"),
        ("00.000.000/0000-00", False, "00.000.000/0000-00"),
        ("11111111111111", False, "11111111111111"),
        ("11.222.333/000A-81", False, "11.222.333/000A-81"),
        ("   ", False, ""),
    ],
)
def test_validar_cnpj(entrada: str, esperado_ok: bool, esperado_saida: str) -> None:
    ok, saida = validar_cnpj(entrada)
    assert ok is esperado_ok
    assert saida == esperado_saida


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("1.250,00", 1250.00),
        ("R$ 12.500,00", 12500.00),
        ("  830.40 ", 830.40),
        ("450,9", 450.90),
        ("10000.00", 10000.00),
        ("-50,00", -50.00),
        ("0,00", 0.00),
        ("", None),
        ("R$  ", None),
        ("abc", None),
        ("12.34.56", None),
        ("12,34,56", None),
    ],
)
def test_normalizar_valor(entrada: str, esperado: float | None) -> None:
    assert normalizar_valor(entrada) == esperado


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("05/12/2026", "05/12/2026"),
        (" 2026-12-06 ", "06/12/2026"),
        ("31/02/2026", None),
        ("2026/12/06", None),
        ("invalida", None),
        ("", None),
    ],
)
def test_normalizar_data(entrada: str, esperado: str | None) -> None:
    assert normalizar_data(entrada) == esperado


def test_decidir_status_registro_regras_e_limites() -> None:
    categorias = {
        "55666777000181": "Marketing",
        "11222333000181": "Tecnologia",
    }

    assert (
        decidir_status_registro(
            valor=None,
            cnpj_valido=True,
            cnpj_digits="11222333000181",
            categorias_fornecedores=categorias,
            limite_alcada=10000.00,
            limite_marketing=5000.00,
        )
        == "ERRO_CRITICO"
    )
    assert (
        decidir_status_registro(
            valor=0.0,
            cnpj_valido=True,
            cnpj_digits="11222333000181",
            categorias_fornecedores=categorias,
            limite_alcada=10000.00,
            limite_marketing=5000.00,
        )
        == "ERRO_CRITICO"
    )
    assert (
        decidir_status_registro(
            valor=300.0,
            cnpj_valido=False,
            cnpj_digits="",
            categorias_fornecedores=categorias,
            limite_alcada=10000.00,
            limite_marketing=5000.00,
        )
        == "REJEITADO_CADASTRO"
    )
    # Mudança de LIMITE_ALCADA altera decisão
    assert (
        decidir_status_registro(
            valor=2500.0,
            cnpj_valido=True,
            cnpj_digits="11222333000181",
            categorias_fornecedores=categorias,
            limite_alcada=2000.00,
            limite_marketing=5000.00,
        )
        == "AUDITORIA"
    )
    # Marketing acima de LIMITE_MARKETING -> AUDITORIA; igual ao limite -> APROVADO
    assert (
        decidir_status_registro(
            valor=5000.01,
            cnpj_valido=True,
            cnpj_digits="55666777000181",
            categorias_fornecedores=categorias,
            limite_alcada=10000.00,
            limite_marketing=5000.00,
        )
        == "AUDITORIA"
    )
    assert (
        decidir_status_registro(
            valor=5000.00,
            cnpj_valido=True,
            cnpj_digits="55666777000181",
            categorias_fornecedores=categorias,
            limite_alcada=10000.00,
            limite_marketing=5000.00,
        )
        == "APROVADO"
    )
    # CNPJ válido não cadastrado não passa pela regra de Marketing
    assert (
        decidir_status_registro(
            valor=8000.00,
            cnpj_valido=True,
            cnpj_digits="00000000000191",
            categorias_fornecedores=categorias,
            limite_alcada=10000.00,
            limite_marketing=5000.00,
        )
        == "APROVADO"
    )


def test_processar_linhas_lote_break_em_erro_critico() -> None:
    linhas = [
        {
            "id_pagamento": "PG-0001",
            "cnpj_fornecedor": "11222333000181",
            "valor": "1.200,00",
            "vencimento": "2026-12-01",
        },
        {
            "id_pagamento": "PG-0002",
            "cnpj_fornecedor": "11.222.333/0001-00",
            "valor": "300,00",
            "vencimento": "02/12/2026",
        },
        {
            "id_pagamento": "PG-0003",
            "cnpj_fornecedor": "22.333.444/0001-81",
            "valor": "-10,00",
            "vencimento": "03/12/2026",
        },
        {
            "id_pagamento": "PG-0004",
            "cnpj_fornecedor": "33.444.555/0001-81",
            "valor": "500,00",
            "vencimento": "04/12/2026",
        },
    ]

    resultado = processar_linhas_lote(
        "lote_teste",
        linhas,
        {"11222333000181": "Tecnologia"},
        limite_alcada=10000.00,
        limite_marketing=5000.00,
    )

    assert [r["status"] for r in resultado] == [
        "APROVADO",
        "REJEITADO_CADASTRO",
        "ERRO_CRITICO",
        "NAO_PROCESSADO",
    ]
    assert resultado[0]["cnpj"] == "11.222.333/0001-81"
    assert resultado[0]["valor"] == "1200.00"
    assert resultado[0]["vencimento"] == "01/12/2026"
    assert resultado[1]["cnpj"] == "11.222.333/0001-00"
    assert resultado[2]["valor"] == ""
    assert resultado[3]["valor"] == ""


def test_arquivo_ausente_gera_log_error_e_finally(caplog: pytest.LogCaptureFixture, tmp_path: Path) -> None:
    logger = logging.getLogger("test_lote_ausente")
    arquivo_inexistente = tmp_path / "nao_existe.csv"

    with caplog.at_level(logging.INFO, logger="test_lote_ausente"):
        resultado = ler_e_processar_arquivo_lote(
            arquivo_inexistente,
            {},
            limite_alcada=10000.00,
            limite_marketing=5000.00,
            logger=logger,
        )

    assert resultado == []
    assert any(rec.levelno == logging.ERROR for rec in caplog.records)
    assert any("Fim da tentativa" in rec.message for rec in caplog.records)


def test_executar_lote_continua_proximo_lote_apos_erro_critico(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dados_dir = tmp_path / "dados"
    lotes_dir = dados_dir / "lotes"
    saida_dir = tmp_path / "saida"
    lotes_dir.mkdir(parents=True)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["documento", "razao_social", "categoria", "email", "moeda"])
    ws.append(["55.666.777/0001-81", "Eco Mkt", "Marketing", "a@b.com", "BRL"])
    wb.save(dados_dir / "fornecedores.xlsx")

    (lotes_dir / "lote_a.csv").write_text(
        "\n".join(
            [
                "id_pagamento;cnpj_fornecedor;valor;vencimento",
                "PG-0001;55.666.777/0001-81;6000,00;10/12/2026",
                "PG-0002;11.222.333/0001-81;;11/12/2026",
                "PG-0003;11.222.333/0001-81;100,00;12/12/2026",
            ]
        ),
        encoding="utf-8",
    )
    (lotes_dir / "lote_b.csv").write_text(
        "\n".join(
            [
                "id_pagamento;cnpj_fornecedor;valor;vencimento",
                "PG-0004;11.222.333/0001-81;150,00;2026-12-13",
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("DADOS_DIR", str(dados_dir))
    monkeypatch.setenv("SAIDA_DIR", str(saida_dir))
    monkeypatch.setenv("LIMITE_ALCADA", "10000.00")
    monkeypatch.setenv("LIMITE_MARKETING", "5000.00")
    settings = load_settings(env_path=tmp_path / ".env_inexistente", override=True)

    resumo = executar_lote(settings, logging.getLogger("test_exec_lote"))
    assert resumo["total_registros"] == 4

    with open(saida_dir / "lote_resultado.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    assert [(r["lote"], r["id_pagamento"], r["status"]) for r in rows] == [
        ("lote_a", "PG-0001", "AUDITORIA"),
        ("lote_a", "PG-0002", "ERRO_CRITICO"),
        ("lote_a", "PG-0003", "NAO_PROCESSADO"),
        ("lote_b", "PG-0004", "APROVADO"),
    ]
    assert rows[3]["vencimento"] == "13/12/2026"
