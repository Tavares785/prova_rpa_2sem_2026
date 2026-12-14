"""Testes unitários do módulo portal (Aulas 08 e 09), sem navegador real nem rede."""

from __future__ import annotations

import csv
import json
import logging
from pathlib import Path
from typing import Any

import pytest
from selenium.common.exceptions import TimeoutException

from config.settings import load_settings
from modules.portal import CENTROS_CUSTO, mapear_centro_custo, processar_portal


def test_mapear_centro_custo() -> None:
    assert mapear_centro_custo("Tecnologia") == "CC-100"
    assert mapear_centro_custo("  marketing ") == "CC-500"
    for cat, cc in CENTROS_CUSTO.items():
        assert mapear_centro_custo(cat) == cc
    with pytest.raises(ValueError):
        mapear_centro_custo("Desconhecida")


class _FakeDriver:
    def __init__(self) -> None:
        self.quit_called = False
        self.current_window_handle = "win-main"
        self.window_handles = ["win-main"]

    def quit(self) -> None:
        self.quit_called = True


def _make_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limite: str = "10000.00") -> Any:
    monkeypatch.setenv("SAIDA_DIR", str(tmp_path / "saida"))
    monkeypatch.setenv("ESTADO_DIR", str(tmp_path / "estado"))
    monkeypatch.setenv("LIMITE_ALCADA", limite)
    monkeypatch.setenv("RA", "6326327")
    return load_settings(env_path=tmp_path / ".env_none", override=True)


def test_processar_portal_alcada_idempotencia_e_resiliencia(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(tmp_path, monkeypatch, limite="10000.00")
    fake_driver = _FakeDriver()

    pendencias_fake = [
        {
            "numero": "FT-5001",
            "fornecedor": "Alfa Tech",
            "cnpj": "11.222.333/0001-81",
            "categoria": "Tecnologia",
            "valor": "3200.00",
            "vencimento": "02/12/2026",
        },
        {
            "numero": "FT-5003",
            "fornecedor": "Caminho Certo",
            "cnpj": "33.444.555/0001-81",
            "categoria": "Logistica",
            "valor": "15800.00",
            "vencimento": "04/12/2026",
        },
        {
            "numero": "FT-5004",
            "fornecedor": "Delta",
            "cnpj": "44.555.666/0001-81",
            "categoria": "Escritorio",
            "valor": "412.35",
            "vencimento": "05/12/2026",
        },
    ]

    monkeypatch.setattr("modules.portal.fazer_login_portal", lambda *a, **kw: None)
    monkeypatch.setattr("modules.portal.extrair_pendencias_portal", lambda *a, **kw: list(pendencias_fake))

    chamadas_aprovar: list[str] = []

    def fake_aprovar(driver: Any, wait: Any, fatura: dict[str, str], st: Any) -> tuple[str, str]:
        chamadas_aprovar.append(fatura["numero"])
        if fatura["numero"] == "FT-5004":
            raise TimeoutException("falha simulada em FT-5004")
        return mapear_centro_custo(fatura["categoria"]), "PRT-AAA111"

    monkeypatch.setattr("modules.portal._aprovar_uma_fatura", fake_aprovar)
    monkeypatch.setattr("modules.portal._recuperar_contexto_driver", lambda *a, **kw: None)

    resumo = processar_portal(
        settings,
        logging.getLogger("test_portal_1"),
        driver_factory=lambda: fake_driver,  # type: ignore[return-value]
    )

    assert fake_driver.quit_called is True
    assert chamadas_aprovar == ["FT-5001", "FT-5004"]
    assert resumo["total_pendencias"] == 3
    assert resumo["aprovadas"] == 1
    assert resumo["aguardando_humano"] == 1

    with open(settings.SAIDA_DIR / "portal_aprovacoes.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows == [
        {"numero": "FT-5001", "centro_custo": "CC-100", "status": "APROVADA", "protocolo": "PRT-AAA111"},
        {"numero": "FT-5003", "centro_custo": "", "status": "AGUARDANDO_HUMANO", "protocolo": ""},
    ]

    # 2ª execução: FT-5001 vem do estado.json sem aprovar de novo; FT-5004 agora passa
    fake_driver_2 = _FakeDriver()
    chamadas_aprovar.clear()
    monkeypatch.setattr(
        "modules.portal._aprovar_uma_fatura",
        lambda d, w, f, s: (chamadas_aprovar.append(f["numero"]) or mapear_centro_custo(f["categoria"]), "PRT-BBB222"),
    )

    resumo_2 = processar_portal(
        settings,
        logging.getLogger("test_portal_2"),
        driver_factory=lambda: fake_driver_2,  # type: ignore[return-value]
    )

    assert fake_driver_2.quit_called is True
    assert chamadas_aprovar == ["FT-5004"]
    assert resumo_2["aprovadas"] == 2

    with open(settings.SAIDA_DIR / "portal_aprovacoes.csv", encoding="utf-8", newline="") as fh:
        rows_2 = list(csv.DictReader(fh))
    assert rows_2 == [
        {"numero": "FT-5001", "centro_custo": "CC-100", "status": "APROVADA", "protocolo": "PRT-AAA111"},
        {"numero": "FT-5003", "centro_custo": "", "status": "AGUARDANDO_HUMANO", "protocolo": ""},
        {"numero": "FT-5004", "centro_custo": "CC-400", "status": "APROVADA", "protocolo": "PRT-BBB222"},
    ]

    estado_data = json.loads((settings.ESTADO_DIR / "estado.json").read_text(encoding="utf-8"))
    assert sorted(estado_data["portal_aprovacoes"].keys()) == ["FT-5001", "FT-5004"]


def test_processar_portal_chama_quit_mesmo_com_erro_no_login(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(tmp_path, monkeypatch)
    fake_driver = _FakeDriver()

    def erro_login(*args: Any, **kwargs: Any) -> None:
        raise TimeoutException("login timeout")

    monkeypatch.setattr("modules.portal.fazer_login_portal", erro_login)

    with pytest.raises(TimeoutException):
        processar_portal(
            settings,
            logging.getLogger("test_portal_quit"),
            driver_factory=lambda: fake_driver,  # type: ignore[return-value]
        )

    assert fake_driver.quit_called is True
