"""Testes unitários do módulo erp_api (Aulas 12 e 13), sem dependência de rede."""

from __future__ import annotations

import csv
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

import openpyxl
import pytest
import requests
from tenacity import wait_none

from config.settings import load_settings
from modules.erp_api import (
    ERP_CSV_COLUNAS,
    carregar_faturas_para_erp,
    executar_erp,
    processar_lancamentos_erp,
    salvar_lancamentos_csv,
)


class _FakeHTTPResponse:
    def __init__(self, status_code: int, payload: dict[str, Any] | None = None) -> None:
        self.status_code = status_code
        self._payload = payload or {}
        self.content = json.dumps(self._payload).encode("utf-8")

    def json(self) -> dict[str, Any]:
        return self._payload


def _make_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, max_retries: int = 3) -> Any:
    monkeypatch.setenv("SAIDA_DIR", str(tmp_path / "saida"))
    monkeypatch.setenv("ESTADO_DIR", str(tmp_path / "estado"))
    monkeypatch.setenv("MAX_RETRIES", str(max_retries))
    monkeypatch.setenv("TOKEN_API", "tk-teste")
    return load_settings(env_path=tmp_path / ".env_none", override=True)


def test_carregar_faturas_para_erp(tmp_path: Path) -> None:
    xlsx = tmp_path / "relatorio_faturas.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "faturas"
    ws.append(
        [
            "arquivo",
            "numero",
            "documento",
            "razao_social",
            "categoria",
            "emissao",
            "vencimento",
            "moeda",
            "valor_original",
            "cotacao",
            "valor_brl",
            "email_contato",
        ]
    )
    ws.append(
        [
            "nf1.pdf",
            "NF-2026-0101",
            "11.222.333/0001-81",
            "Alfa",
            "Tecnologia",
            "03/11/2026",
            "03/12/2026",
            "BRL",
            1500.0,
            1,
            1500.0,
            "a@a.com",
        ]
    )
    wb.save(xlsx)

    itens = carregar_faturas_para_erp(xlsx)
    assert itens == [
        {
            "numero": "NF-2026-0101",
            "documento": "11.222.333/0001-81",
            "vencimento": "03/12/2026",
            "valor_brl": 1500.0,
        }
    ]

    with pytest.raises(FileNotFoundError):
        carregar_faturas_para_erp(tmp_path / "inexistente.xlsx")


def test_processar_lancamentos_retry_status_http_e_sem_retry_definitivos(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(tmp_path, monkeypatch, max_retries=3)
    faturas = [
        {"numero": "NF-2026-0001", "documento": "11.222.333/0001-81", "vencimento": "01/12/2026", "valor_brl": 100.0},
        {"numero": "NF-2026-0002", "documento": "11.222.333/0001-81", "vencimento": "02/12/2026", "valor_brl": 200.0},
        {"numero": "NF-2026-0003", "documento": "11.222.333/0001-81", "vencimento": "03/12/2026", "valor_brl": 300.0},
        {"numero": "NF-2026-0004", "documento": "11.222.333/0001-81", "vencimento": "04/12/2026", "valor_brl": 400.0},
        {"numero": "NF-2026-0005", "documento": "11.222.333/0001-81", "vencimento": "05/12/2026", "valor_brl": 500.0},
        {"numero": "NF-2026-0006", "documento": "11.222.333/0001-81", "vencimento": "06/12/2026", "valor_brl": 600.0},
    ]

    contagem: dict[str, int] = {}
    threads_vistas: set[str] = set()
    lock = threading.Lock()

    def fake_post(url: str, json: dict[str, Any], headers: dict[str, str], timeout: float) -> _FakeHTTPResponse:
        assert headers["Authorization"] == "Bearer tk-teste"
        num = json["numero"]
        time.sleep(0.01)
        with lock:
            threads_vistas.add(threading.current_thread().name)
            contagem[num] = contagem.get(num, 0) + 1
            n = contagem[num]

        if num == "NF-2026-0001":
            return _FakeHTTPResponse(201, {"id_erp": "ERP-001"})
        if num == "NF-2026-0002":
            # 2x 503 depois 201
            if n <= 2:
                return _FakeHTTPResponse(503, {"erro": "instavel"})
            return _FakeHTTPResponse(201, {"id_erp": "ERP-002"})
        if num == "NF-2026-0003":
            # Sempre erro de conexão -> esgota MAX_RETRIES=3
            raise requests.ConnectionError("falha simulada")
        if num == "NF-2026-0004":
            return _FakeHTTPResponse(409, {"erro": "ja existe"})
        if num == "NF-2026-0005":
            return _FakeHTTPResponse(400, {"erro": "dados invalidos"})
        return _FakeHTTPResponse(401, {"erro": "nao autorizado"})

    resultados = processar_lancamentos_erp(
        faturas,
        settings,
        logging.getLogger("test_erp_api"),
        num_workers=2,
        post_fn=fake_post,  # type: ignore[arg-type]
        wait_strategy=wait_none(),
    )

    assert len(threads_vistas) >= 2
    assert resultados == [
        {"numero": "NF-2026-0001", "status": "LANCADO", "id_erp": "ERP-001", "tentativas": 1},
        {"numero": "NF-2026-0002", "status": "LANCADO", "id_erp": "ERP-002", "tentativas": 3},
        {"numero": "NF-2026-0003", "status": "FALHA", "id_erp": "", "tentativas": 3},
        {"numero": "NF-2026-0004", "status": "JA_LANCADO", "id_erp": "", "tentativas": 1},
        {"numero": "NF-2026-0005", "status": "FALHA", "id_erp": "", "tentativas": 1},
        {"numero": "NF-2026-0006", "status": "FALHA", "id_erp": "", "tentativas": 1},
    ]

    # Verifica estado.json salvo apenas para LANCADO e JA_LANCADO
    estado_data = json.loads((settings.ESTADO_DIR / "estado.json").read_text(encoding="utf-8"))
    assert sorted(estado_data["erp_lancados"].keys()) == [
        "NF-2026-0001",
        "NF-2026-0002",
        "NF-2026-0004",
    ]


def test_idempotencia_segunda_execucao_sem_post(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(tmp_path, monkeypatch, max_retries=3)
    faturas = [
        {"numero": "NF-2026-0001", "documento": "11.222.333/0001-81", "vencimento": "01/12/2026", "valor_brl": 100.0},
        {"numero": "NF-2026-0002", "documento": "11.222.333/0001-81", "vencimento": "02/12/2026", "valor_brl": 200.0},
    ]

    chamadas: list[str] = []

    def post_primeira(url: str, json: dict[str, Any], headers: dict[str, str], timeout: float) -> _FakeHTTPResponse:
        chamadas.append(json["numero"])
        return _FakeHTTPResponse(201, {"id_erp": f"ERP-{json['numero'][-4:]}"})

    processar_lancamentos_erp(
        faturas,
        settings,
        logging.getLogger("test_erp_idem_1"),
        post_fn=post_primeira,  # type: ignore[arg-type]
        wait_strategy=wait_none(),
    )
    assert len(chamadas) == 2

    chamadas.clear()

    def post_segunda(url: str, json: dict[str, Any], headers: dict[str, str], timeout: float) -> _FakeHTTPResponse:
        chamadas.append(json["numero"])
        return _FakeHTTPResponse(500, {})

    res_2 = processar_lancamentos_erp(
        faturas,
        settings,
        logging.getLogger("test_erp_idem_2"),
        post_fn=post_segunda,  # type: ignore[arg-type]
        wait_strategy=wait_none(),
    )
    assert chamadas == []
    assert res_2 == [
        {"numero": "NF-2026-0001", "status": "JA_LANCADO", "id_erp": "ERP-0001", "tentativas": 0},
        {"numero": "NF-2026-0002", "status": "JA_LANCADO", "id_erp": "ERP-0002", "tentativas": 0},
    ]


def test_executar_erp_e_salvar_csv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _make_settings(tmp_path, monkeypatch, max_retries=2)
    settings.SAIDA_DIR.mkdir(parents=True)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "faturas"
    ws.append(["numero", "documento", "vencimento", "valor_brl"])
    ws.append(["NF-2026-0101", "11.222.333/0001-81", "03/12/2026", 1500.0])
    wb.save(settings.SAIDA_DIR / "relatorio_faturas.xlsx")

    monkeypatch.setattr(
        "modules.erp_api.requests.post",
        lambda *args, **kwargs: _FakeHTTPResponse(201, {"id_erp": "ERP-ABC"}),
    )

    resumo = executar_erp(settings, logging.getLogger("test_exec_erp"))
    assert resumo["total_faturas"] == 1
    assert resumo["por_status"] == {"LANCADO": 1}

    with open(settings.SAIDA_DIR / "lancamentos_erp.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows == [
        {
            "numero": "NF-2026-0101",
            "status": "LANCADO",
            "id_erp": "ERP-ABC",
            "tentativas": "1",
        }
    ]

    csv_custom = tmp_path / "out.csv"
    salvar_lancamentos_csv(csv_custom, rows)
    with open(csv_custom, encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    assert tuple(header) == ERP_CSV_COLUNAS
