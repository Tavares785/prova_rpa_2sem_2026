
import csv
from unittest.mock import Mock, patch

import requests

from robo.modules import erp


def criar_pagamento() -> dict[str, str]:
    return {
        "numero": "PG-TESTE-001",
        "documento": "11.222.333/0001-81",
        "vencimento": "15/12/2026",
        "valor_brl": "1500.00",
    }


def criar_resposta(status_code: int) -> Mock:
    resposta = Mock()
    resposta.status_code = status_code
    return resposta


def test_ler_pagamentos_retorna_somente_aprovados(tmp_path):
    arquivo = tmp_path / "lote_resultado.csv"

    with open(
        arquivo,
        "w",
        encoding="utf-8",
        newline="",
    ) as destino:
        escritor = csv.DictWriter(
            destino,
            fieldnames=[
                "lote",
                "id_pagamento",
                "cnpj",
                "valor",
                "vencimento",
                "status",
            ],
        )
        escritor.writeheader()

        escritor.writerow({
            "lote": "lote_01",
            "id_pagamento": "PG-001",
            "cnpj": "11.222.333/0001-81",
            "valor": "100.00",
            "vencimento": "10/12/2026",
            "status": "APROVADO",
        })

        escritor.writerow({
            "lote": "lote_01",
            "id_pagamento": "PG-002",
            "cnpj": "22.333.444/0001-81",
            "valor": "200.00",
            "vencimento": "11/12/2026",
            "status": "AUDITORIA",
        })

    with patch.object(erp, "ARQUIVO_ENTRADA", arquivo):
        pagamentos = erp.ler_pagamentos()

    assert len(pagamentos) == 1
    assert pagamentos[0]["numero"] == "PG-001"


def test_enviar_pagamento_retorna_lancado():
    pagamento = criar_pagamento()
    sessao = Mock()
    sessao.post.return_value = criar_resposta(201)

    with patch.object(erp, "registrar_item") as registrar:
        resultado = erp.enviar_pagamento(pagamento, sessao)

    assert resultado["status"] == "LANCADO"
    sessao.post.assert_called_once()
    registrar.assert_called_once()


def test_enviar_pagamento_retorna_ja_lancado():
    pagamento = criar_pagamento()
    sessao = Mock()
    sessao.post.return_value = criar_resposta(409)

    with patch.object(erp, "registrar_item") as registrar:
        resultado = erp.enviar_pagamento(pagamento, sessao)

    assert resultado["status"] == "JA_LANCADO"
    sessao.post.assert_called_once()
    registrar.assert_called_once()


def test_enviar_pagamento_nao_repete_erro_400():
    pagamento = criar_pagamento()
    sessao = Mock()
    sessao.post.return_value = criar_resposta(400)

    with patch.object(erp, "registrar_item"):
        resultado = erp.enviar_pagamento(pagamento, sessao)

    assert resultado["status"] == "ERRO"
    sessao.post.assert_called_once()


def test_enviar_pagamento_repete_apos_503():
    pagamento = criar_pagamento()
    sessao = Mock()

    sessao.post.side_effect = [
        criar_resposta(503),
        criar_resposta(201),
    ]

    with (
        patch.object(erp, "registrar_item"),
        patch.object(erp.time, "sleep"),
    ):
        resultado = erp.enviar_pagamento(pagamento, sessao)

    assert resultado["status"] == "LANCADO"
    assert sessao.post.call_count == 2


def test_enviar_pagamento_nao_envia_se_estado_concluido():
    pagamento = criar_pagamento()
    sessao = Mock()

    with patch.object(erp, "item_concluido", return_value=True):
        resultado = erp.enviar_pagamento(pagamento, sessao)

    assert resultado["status"] == "JA_LANCADO"
    sessao.post.assert_not_called()


def test_enviar_pagamento_retorna_erro_de_conexao():
    pagamento = criar_pagamento()
    sessao = Mock()

    sessao.post.side_effect = requests.exceptions.ConnectionError(
        "Conexão indisponível"
    )

    with (
        patch.object(erp, "registrar_item"),
        patch.object(erp.time, "sleep"),
    ):
        resultado = erp.enviar_pagamento(pagamento, sessao)

    assert resultado["status"] == "ERRO"
