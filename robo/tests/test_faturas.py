from decimal import Decimal

from robo.modules.faturas import (
    normalizar_documento,
    formatar_documento,
    normalizar_data,
    converter_valor,
    extrair_dados,
    gerar_anomalias,
)


def test_normalizar_documento():
    assert normalizar_documento("11.222.333/0001-81") == "11222333000181"


def test_formatar_documento():
    assert formatar_documento("11222333000181") == "11.222.333/0001-81"


def test_formatar_documento_estrangeiro():
    assert formatar_documento("512345678") == "512345678"


def test_normalizar_data_brasileira():
    assert normalizar_data("03/11/2026") == "03/11/2026"


def test_normalizar_data_internacional():
    assert normalizar_data("2026-11-03") == "03/11/2026"


def test_normalizar_data_invalida():
    assert normalizar_data("2026-15-40") is None


def test_converter_valor_brasileiro():
    assert converter_valor("R$ 1.500,00") == Decimal("1500.00")


def test_converter_valor_internacional():
    assert converter_valor("1,200.00") == Decimal("1200.00")


def test_converter_valor_decimal_ponto():
    assert converter_valor("850.50") == Decimal("850.50")


def test_converter_valor_vazio():
    try:
        converter_valor("")
        assert False, "Deveria gerar ValueError"
    except ValueError:
        assert True


def test_extrair_nota_brasileira():
    texto = """
    Numero: NF-2026-0001
    CNPJ: 11.222.333/0001-81
    Emissao: 03/11/2026
    Vencimento: 03/12/2026
    VALOR TOTAL: R$ 1.500,00
    faturamento@alfatec.com.br
    """

    dados = extrair_dados(texto)

    assert dados["numero"] == "NF-2026-0001"
    assert dados["documento"] == "11222333000181"
    assert dados["emissao"] == "03/11/2026"
    assert dados["vencimento"] == "03/12/2026"
    assert dados["valor_original"] == Decimal("1500.00")
    assert dados["email_contato"] == "faturamento@alfatec.com.br"


def test_extrair_nota_doc_no_sem_dois_pontos():
    texto = """
    Doc No. NF-2026-0102
    Supplier ID 22333444000181
    Issue date 2026-11-04
    Due 2026-12-04
    Total: 2380.75
    contas@brilholimpeza.com.br
    """

    dados = extrair_dados(texto)

    assert dados["numero"] == "NF-2026-0102"
    assert dados["documento"] == "22333444000181"
    assert dados["emissao"] == "04/11/2026"
    assert dados["vencimento"] == "04/12/2026"
    assert dados["valor_original"] == Decimal("2380.75")


def test_extrair_nota_estrangeira():
    texto = """
    Invoice number: NF-2026-0109
    Tax ID: 512345678
    Issue date: 2026-11-11
    Due date: 2026-12-11
    Total: USD 1,200.00
    billing@cloudnorth.io
    """

    dados = extrair_dados(texto)

    assert dados["numero"] == "NF-2026-0109"
    assert dados["documento"] == "512345678"
    assert dados["valor_original"] == Decimal("1200.00")
    assert dados["email_contato"] == "billing@cloudnorth.io"


def test_extrair_nota_sem_valor():
    texto = """
    Doc No. NF-2026-0114
    Supplier ID 55666777000181
    Issue date 2026-11-16
    Due 2026-12-16
    nf@ecomkt.com.br
    """

    dados = extrair_dados(texto)

    assert dados["numero"] == "NF-2026-0114"
    assert dados["valor_original"] is None


def test_gerar_anomalia_valor_acima_alcada():
    from robo.config import settings

    faturas = [
        {
            "arquivo": "nf-teste.pdf",
            "numero": "NF-2026-0001",
            "emissao": "03/11/2026",
            "vencimento": "03/12/2026",
            "valor_brl": settings.LIMITE_ALCADA + 1,
        }
    ]

    anomalias = gerar_anomalias(faturas)

    assert len(anomalias) == 1
    assert anomalias[0]["tipo"] == "VALOR_ACIMA_ALCADA"


def test_gerar_anomalia_vencimento_anterior():
    faturas = [
        {
            "arquivo": "nf-teste.pdf",
            "numero": "NF-2026-0001",
            "emissao": "10/12/2026",
            "vencimento": "03/12/2026",
            "valor_brl": 100,
        }
    ]

    anomalias = gerar_anomalias(faturas)

    assert any(
        item["tipo"] == "VENCIMENTO_ANTES_EMISSAO"
        for item in anomalias
    )


def test_gerar_anomalia_numero_duplicado():
    faturas = [
        {
            "arquivo": "nf-1.pdf",
            "numero": "NF-2026-0001",
            "emissao": "03/11/2026",
            "vencimento": "03/12/2026",
            "valor_brl": 100,
        },
        {
            "arquivo": "nf-2.pdf",
            "numero": "NF-2026-0001",
            "emissao": "04/11/2026",
            "vencimento": "04/12/2026",
            "valor_brl": 200,
        },
    ]

    anomalias = gerar_anomalias(faturas)

    duplicadas = [
        item for item in anomalias
        if item["tipo"] == "NUMERO_DUPLICADO"
    ]

    assert len(duplicadas) == 2
