
import json

from robo.estado import controle


def test_carregar_estado_vazio(tmp_path, monkeypatch):
    arquivo = tmp_path / "estado.json"
    monkeypatch.setattr(controle, "ARQUIVO_ESTADO", arquivo)

    estado = controle.carregar_estado()

    assert estado == {}


def test_registrar_e_consultar_item(tmp_path, monkeypatch):
    arquivo = tmp_path / "estado.json"
    monkeypatch.setattr(controle, "ARQUIVO_ESTADO", arquivo)

    controle.registrar_item(
        "ERP:PG-001",
        "LANCADO",
        {"numero": "PG-001"},
    )

    item = controle.consultar_item("ERP:PG-001")

    assert item["status"] == "LANCADO"
    assert item["detalhes"]["numero"] == "PG-001"


def test_item_concluido_retorna_true(tmp_path, monkeypatch):
    arquivo = tmp_path / "estado.json"
    monkeypatch.setattr(controle, "ARQUIVO_ESTADO", arquivo)

    controle.registrar_item("ERP:PG-001", "LANCADO")

    assert controle.item_concluido("ERP:PG-001") is True


def test_item_nao_concluido_retorna_false(tmp_path, monkeypatch):
    arquivo = tmp_path / "estado.json"
    monkeypatch.setattr(controle, "ARQUIVO_ESTADO", arquivo)

    controle.registrar_item("ERP:PG-002", "ERRO")

    assert controle.item_concluido("ERP:PG-002") is False


def test_limpar_estado_remove_arquivo(tmp_path, monkeypatch):
    arquivo = tmp_path / "estado.json"
    monkeypatch.setattr(controle, "ARQUIVO_ESTADO", arquivo)

    controle.registrar_item("ERP:PG-001", "LANCADO")
    controle.limpar_estado()

    assert not arquivo.exists()
    assert controle.consultar_item("ERP:PG-001") is None


def test_estado_salvo_em_json(tmp_path, monkeypatch):
    arquivo = tmp_path / "estado.json"
    monkeypatch.setattr(controle, "ARQUIVO_ESTADO", arquivo)

    controle.registrar_item("ERP:PG-003", "JA_LANCADO")

    with open(arquivo, "r", encoding="utf-8") as entrada:
        dados = json.load(entrada)

    assert dados["ERP:PG-003"]["status"] == "JA_LANCADO"
