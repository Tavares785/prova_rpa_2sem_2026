import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules.lote import avaliar_linha_lote, normalizar_data, normalizar_valor, validar_cnpj


def test_validar_cnpj():
    assert validar_cnpj("11.222.333/0001-81") is True
    assert validar_cnpj("11222333000181") is True
    assert validar_cnpj("11.222.333/0001-80") is False
    assert validar_cnpj("00.000.000/0000-00") is False
    assert validar_cnpj("") is False


def test_normalizar_valor_e_data():
    assert normalizar_valor("1.250,00") == 1250.00
    assert normalizar_valor("R$ 12.500,00") == 12500.00
    assert normalizar_valor("830.40") == 830.40
    assert normalizar_valor("450,9") == 450.90
    assert normalizar_valor("") is None
    assert normalizar_data("2026-12-15") == "15/12/2026"
    assert normalizar_data("15/12/2026") == "15/12/2026"


def test_regras_lote():
    cats = {"55666777000181": "Marketing", "11222333000181": "Tecnologia"}
    r1, q1 = avaliar_linha_lote({"id_pagamento": "PG-1", "cnpj_fornecedor": "11222333000181", "valor": "0", "vencimento": "2026-12-10"}, cats, 10000.0, 5000.0)
    assert r1["status"] == "ERRO_CRITICO" and q1 is True

    r2, q2 = avaliar_linha_lote({"id_pagamento": "PG-2", "cnpj_fornecedor": "99999999000100", "valor": "500,00", "vencimento": "2026-12-10"}, cats, 10000.0, 5000.0)
    assert r2["status"] == "REJEITADO_CADASTRO" and q2 is False

    r3, _ = avaliar_linha_lote({"id_pagamento": "PG-3", "cnpj_fornecedor": "11222333000181", "valor": "15000,00", "vencimento": "2026-12-10"}, cats, 10000.0, 5000.0)
    assert r3["status"] == "AUDITORIA"

    r4, _ = avaliar_linha_lote({"id_pagamento": "PG-4", "cnpj_fornecedor": "55666777000181", "valor": "6000,00", "vencimento": "2026-12-10"}, cats, 10000.0, 5000.0)
    assert r4["status"] == "AUDITORIA"

    r5, _ = avaliar_linha_lote({"id_pagamento": "PG-5", "cnpj_fornecedor": "11222333000181", "valor": "4500,00", "vencimento": "2026-12-10"}, cats, 10000.0, 5000.0)
    assert r5["status"] == "APROVADO"
