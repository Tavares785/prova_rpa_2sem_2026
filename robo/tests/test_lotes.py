from decimal import Decimal

from robo.modules.lotes import processar_linha


FORNECEDORES = {
    "11222333000181": "Tecnologia",
    "55666777000181": "Marketing",
    "88999000000198": "Marketing",
}


def criar_linha(cnpj, valor, vencimento="05/12/2026"):
    return {
        "id_pagamento": "PG-TESTE",
        "cnpj_fornecedor": cnpj,
        "valor": valor,
        "vencimento": vencimento,
    }


def test_pagamento_aprovado():
    linha = criar_linha("11.222.333/0001-81", "1.250,00")
    resultado = processar_linha(linha, FORNECEDORES)
    assert resultado["status"] == "APROVADO"


def test_cnpj_invalido():
    linha = criar_linha("11.222.333/0001-00", "300,00")
    resultado = processar_linha(linha, FORNECEDORES)
    assert resultado["status"] == "REJEITADO_CADASTRO"


def test_valor_acima_alcada():
    linha = criar_linha("11.222.333/0001-81", "10.000,01")
    resultado = processar_linha(linha, FORNECEDORES)
    assert resultado["status"] == "AUDITORIA"


def test_valor_exatamente_na_alcada():
    linha = criar_linha("11.222.333/0001-81", "10.000,00")
    resultado = processar_linha(linha, FORNECEDORES)
    assert resultado["status"] == "APROVADO"


def test_marketing_acima_limite():
    linha = criar_linha("55.666.777/0001-81", "5.000,01")
    resultado = processar_linha(linha, FORNECEDORES)
    assert resultado["status"] == "AUDITORIA"


def test_marketing_no_limite():
    linha = criar_linha("55.666.777/0001-81", "5.000,00")
    resultado = processar_linha(linha, FORNECEDORES)
    assert resultado["status"] == "APROVADO"


def test_valor_zero():
    linha = criar_linha("11.222.333/0001-81", "0,00")
    resultado = processar_linha(linha, FORNECEDORES)
    assert resultado["status"] == "ERRO_CRITICO"


def test_valor_negativo():
    linha = criar_linha("11.222.333/0001-81", "-50,00")
    resultado = processar_linha(linha, FORNECEDORES)
    assert resultado["status"] == "ERRO_CRITICO"


def test_valor_vazio():
    linha = criar_linha("11.222.333/0001-81", "")
    resultado = processar_linha(linha, FORNECEDORES)
    assert resultado["status"] == "ERRO_CRITICO"


def test_data_invalida():
    linha = criar_linha(
        "11.222.333/0001-81",
        "500,00",
        "31/02/2026",
    )
    resultado = processar_linha(linha, FORNECEDORES)
    assert resultado["status"] == "REJEITADO_CADASTRO"

def test_interromper_lote_e_continuar_proximo(tmp_path, monkeypatch):
    import csv
    import robo.modules.lotes as modulo

    pasta = tmp_path / "lotes"
    pasta.mkdir()

    lote1 = pasta / "lote_01.csv"
    lote2 = pasta / "lote_02.csv"

    cabecalho = "id_pagamento;cnpj_fornecedor;valor;vencimento\n"

    lote1.write_text(
        cabecalho
        + "PG-01;11.222.333/0001-81;100,00;05/12/2026\n"
        + "PG-02;11.222.333/0001-81;0,00;06/12/2026\n"
        + "PG-03;11.222.333/0001-81;200,00;07/12/2026\n",
        encoding="utf-8",
    )

    lote2.write_text(
        cabecalho
        + "PG-04;11.222.333/0001-81;300,00;08/12/2026\n",
        encoding="utf-8",
    )

    arquivo_saida = tmp_path / "resultado.csv"

    monkeypatch.setattr(modulo, "PASTA_LOTES", pasta)
    monkeypatch.setattr(modulo, "ARQUIVO_SAIDA", arquivo_saida)
    monkeypatch.setattr(
        modulo,
        "carregar_fornecedores",
        lambda: FORNECEDORES,
    )

    resultados = modulo.processar_lotes()

    assert [r["status"] for r in resultados] == [
        "APROVADO",
        "ERRO_CRITICO",
        "NAO_PROCESSADO",
        "APROVADO",
    ]

    with arquivo_saida.open(encoding="utf-8", newline="") as arquivo:
        linhas = list(csv.DictReader(arquivo))

    assert len(linhas) == 4
    assert linhas[2]["status"] == "NAO_PROCESSADO"
