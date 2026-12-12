from modules.lote import (
    normalizar_data,
    normalizar_valor,
    processar_linhas_lote,
    validar_cnpj,
)


def test_validar_cnpj():
    assert validar_cnpj("11.222.333/0001-81") is True
    assert validar_cnpj("11222333000181") is True
    assert validar_cnpj("11.111.111/1111-11") is False
    assert validar_cnpj("123") is False


def test_normalizar_valor():
    assert normalizar_valor("R$ 1.250,00") == 1250.00
    assert normalizar_valor("830.40") == 830.40
    assert normalizar_valor("450,9") == 450.90
    assert normalizar_valor("abc") is None


def test_normalizar_data():
    assert normalizar_data("2026-05-10") == "10/05/2026"
    assert normalizar_data("10/05/2026") == "10/05/2026"


def test_normalizar_data_invalida():
    assert normalizar_data("") in ("", None)
    assert normalizar_data("data-invalida") in ("", "data-invalida", None)
    assert normalizar_data("32/13/2026") in ("", "32/13/2026", None)


def test_regras_lote_break_e_marketing():
    linhas = [
        {"id_pagamento": "1", "cnpj_fornecedor": "11222333000181", "valor": "6000,00", "vencimento": "2026-05-01"},
        {"id_pagamento": "2", "cnpj_fornecedor": "11222333000181", "valor": "-10", "vencimento": "2026-05-01"},
        {"id_pagamento": "3", "cnpj_fornecedor": "11222333000181", "valor": "100,00", "vencimento": "2026-05-01"},
    ]
    res = processar_linhas_lote("lote_01", linhas, {"11222333000181": "Marketing"}, 10000.0, 5000.0)
    assert [r["status"] for r in res] == ["AUDITORIA", "ERRO_CRITICO", "NAO_PROCESSADO"]


def test_mudanca_limite_alcada():
    linhas = [
        {"id_pagamento": "10", "cnpj_fornecedor": "11222333000181", "valor": "7500,00", "vencimento": "2026-05-01"},
    ]
    res_aprovado = processar_linhas_lote("lote_01", linhas, {}, limite_alcada=10000.0, limite_marketing=5000.0)
    res_auditoria = processar_linhas_lote("lote_01", linhas, {}, limite_alcada=5000.0, limite_marketing=5000.0)
    assert res_aprovado[0]["status"] == "APROVADO"
    assert res_auditoria[0]["status"] == "AUDITORIA"