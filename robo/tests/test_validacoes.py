import pytest
from decimal import Decimal

from robo.modules.validacoes import (
    validar_cnpj,
    converter_valor,
    normalizar_data,
)


@pytest.mark.parametrize(
    "cnpj",
    [
        "11.222.333/0001-81",
        "11222333000181",
    ],
)
def test_cnpj_valido(cnpj):
    assert validar_cnpj(cnpj) is True


@pytest.mark.parametrize(
    "cnpj",
    [
        "11.222.333/0001-00",
        "123456",
        "11111111111111",
        "",
    ],
)
def test_cnpj_invalido(cnpj):
    assert validar_cnpj(cnpj) is False


@pytest.mark.parametrize(
    "valor, esperado",
    [
        ("1.250,00", Decimal("1250.00")),
        ("R$ 12.500,00", Decimal("12500.00")),
        ("830.40", Decimal("830.40")),
        ("450,9", Decimal("450.9")),
    ],
)
def test_converter_valor(valor, esperado):
    assert converter_valor(valor) == esperado


@pytest.mark.parametrize("valor", ["", "abc", "R$", "NaN", "Infinity"])
def test_valor_invalido(valor):
    with pytest.raises(ValueError):
        converter_valor(valor)


@pytest.mark.parametrize(
    "data, esperado",
    [
        ("05/12/2026", "05/12/2026"),
        ("2026-12-06", "06/12/2026"),
    ],
)
def test_normalizar_data(data, esperado):
    assert normalizar_data(data) == esperado


@pytest.mark.parametrize(
    "data",
    [
        "31/02/2026",
        "2026-13-01",
        "data inválida",
        "",
    ],
)
def test_data_invalida(data):
    with pytest.raises(ValueError):
        normalizar_data(data)
