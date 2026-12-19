
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation


def validar_cnpj(cnpj: str) -> bool:
    numeros = re.sub(r"\D", "", str(cnpj))

    if len(numeros) != 14 or len(set(numeros)) == 1:
        return False

    def calcular_digito(base: str, pesos: list[int]) -> str:
        soma = sum(
            int(numero) * peso
            for numero, peso in zip(base, pesos)
        )
        resto = soma % 11
        return str(0 if resto < 2 else 11 - resto)

    primeiro = calcular_digito(
        numeros[:12],
        [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2],
    )

    segundo = calcular_digito(
        numeros[:12] + primeiro,
        [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2],
    )

    return numeros[-2:] == primeiro + segundo


def converter_valor(valor: str) -> Decimal:
    texto = str(valor).strip()
    texto = texto.replace("R$", "").replace(" ", "")

    if not texto:
        raise ValueError("Valor vazio")

    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")

    try:
        numero = Decimal(texto)
    except InvalidOperation as erro:
        raise ValueError("Valor inválido") from erro

    if not numero.is_finite():
        raise ValueError("Valor inválido")

    return numero


def normalizar_data(data: str) -> str:
    texto = str(data).strip()

    formatos = ("%d/%m/%Y", "%Y-%m-%d")

    for formato in formatos:
        try:
            data_convertida = datetime.strptime(texto, formato)
            return data_convertida.strftime("%d/%m/%Y")
        except ValueError:
            continue

    raise ValueError("Data inválida")
