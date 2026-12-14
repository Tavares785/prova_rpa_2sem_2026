"""Testes unitários do módulo desktop (Aulas 06 e 07), sem dependência de GUI real."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from config.settings import load_settings
from modules.desktop import (
    ERP_ERROR_WINDOW_TITLE,
    ERP_WINDOW_TITLE,
    carregar_pagamentos_aprovados,
    executar_desktop,
    formatar_valor_erp,
    lancar_pagamentos_desktop,
)


class _FakeWindow:
    def __init__(self, title: str, *, minimized: bool = False) -> None:
        self.title = title
        self.isMinimized = minimized
        self.left = 100
        self.top = 100
        self.width = 496
        self.height = 339
        self.restored = False
        self.activated = False

    def restore(self) -> None:
        self.restored = True
        self.isMinimized = False

    def activate(self) -> None:
        self.activated = True


class _FakePyAutoGUI:
    def __init__(self, *, window_open: bool = True, error_on_write_contains: str | None = None) -> None:
        self.FAILSAFE = False
        self.PAUSE = 0.0
        self.window_open = window_open
        self.error_on_write_contains = error_on_write_contains
        self.erp_window = _FakeWindow(ERP_WINDOW_TITLE, minimized=True)
        self.error_modal_open = False
        self.pending_error = False
        self.events: list[tuple[Any, ...]] = []
        self.screenshots: list[str] = []

    def getWindowsWithTitle(self, title: str) -> list[_FakeWindow]:
        if title == ERP_WINDOW_TITLE and self.window_open:
            return [self.erp_window]
        if title == ERP_ERROR_WINDOW_TITLE and self.error_modal_open:
            return [_FakeWindow(ERP_ERROR_WINDOW_TITLE)]
        return []

    def click(self, x: int, y: int) -> None:
        self.events.append(("click", x, y))

    def hotkey(self, *keys: str) -> None:
        self.events.append(("hotkey", *keys))

    def press(self, key: str) -> None:
        self.events.append(("press", key))
        if key == "enter":
            if self.error_modal_open:
                self.error_modal_open = False
            elif self.pending_error:
                self.error_modal_open = True
                self.pending_error = False

    def write(self, text: str, interval: float = 0.0) -> None:
        self.events.append(("write", text))
        if self.error_on_write_contains and self.error_on_write_contains in text:
            self.pending_error = True

    def screenshot(self, path: str) -> None:
        self.screenshots.append(path)
        Path(path).write_bytes(b"PNG_FAKE")


def test_formatar_valor_erp() -> None:
    assert formatar_valor_erp("1250.00") == "1250,00"
    assert formatar_valor_erp("830.40") == "830,40"
    with pytest.raises(ValueError):
        formatar_valor_erp("0.00")
    with pytest.raises(ValueError):
        formatar_valor_erp("abc")


def test_carregar_pagamentos_aprovados_filtra_e_ordena(tmp_path: Path) -> None:
    csv_path = tmp_path / "lote_resultado.csv"
    csv_path.write_text(
        "\n".join(
            [
                "lote,id_pagamento,cnpj,valor,vencimento,status",
                "lote_01,PG-0101,11.222.333/0001-81,1250.00,05/12/2026,APROVADO",
                "lote_01,PG-0102,33.444.555/0001-81,12500.00,07/12/2026,AUDITORIA",
                "lote_02,PG-0201,88.999.000/0001-98,640.00,14/12/2026,APROVADO",
                "lote_02,PG-0204,,,,ERRO_CRITICO",
            ]
        ),
        encoding="utf-8",
    )

    aprovados = carregar_pagamentos_aprovados(csv_path)

    assert aprovados == [
        {
            "id_pagamento": "PG-0101",
            "cnpj": "11.222.333/0001-81",
            "valor": "1250,00",
            "vencimento": "05/12/2026",
        },
        {
            "id_pagamento": "PG-0201",
            "cnpj": "88.999.000/0001-98",
            "valor": "640,00",
            "vencimento": "14/12/2026",
        },
    ]


def test_carregar_pagamentos_aprovados_arquivo_ausente(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        carregar_pagamentos_aprovados(tmp_path / "inexistente.csv")


def test_lancar_pagamentos_desktop_erro_quando_janela_fechada(tmp_path: Path) -> None:
    fake_gui = _FakePyAutoGUI(window_open=False)

    with pytest.raises(RuntimeError, match=ERP_WINDOW_TITLE):
        lancar_pagamentos_desktop(
            [
                {
                    "id_pagamento": "PG-0101",
                    "cnpj": "11.222.333/0001-81",
                    "valor": "1250,00",
                    "vencimento": "05/12/2026",
                }
            ],
            tmp_path / "evidencias",
            logging.getLogger("test_desktop_closed"),
            gui=fake_gui,
            sleep_fn=lambda _: None,
        )

    assert fake_gui.FAILSAFE is True
    assert fake_gui.PAUSE > 0
    assert fake_gui.events == []
    assert fake_gui.screenshots == []


def test_lancar_pagamentos_desktop_digita_ordem_tab_e_salva_evidencias(tmp_path: Path) -> None:
    fake_gui = _FakePyAutoGUI(window_open=True)
    evidencias_dir = tmp_path / "evidencias"

    resumo = lancar_pagamentos_desktop(
        [
            {
                "id_pagamento": "PG-0101",
                "cnpj": "11.222.333/0001-81",
                "valor": "1250,00",
                "vencimento": "05/12/2026",
            }
        ],
        evidencias_dir,
        logging.getLogger("test_desktop_ok"),
        gui=fake_gui,
        sleep_fn=lambda _: None,
    )

    assert resumo["lancados"] == 1
    assert resumo["falhas"] == 0
    assert fake_gui.erp_window.restored is True
    assert fake_gui.erp_window.activated is True
    assert (evidencias_dir / "antes_primeiro_lancamento.png").exists()
    assert (evidencias_dir / "depois_ultimo_lancamento.png").exists()

    escritas = [ev[1] for ev in fake_gui.events if ev[0] == "write"]
    assert escritas == ["PG-0101", "11.222.333/0001-81", "1250,00", "05/12/2026"]
    teclas = [ev[1] for ev in fake_gui.events if ev[0] == "press"]
    assert teclas == ["backspace", "tab", "tab", "tab", "enter"]


def test_lancar_pagamentos_desktop_recupera_de_modal_de_erro(tmp_path: Path) -> None:
    fake_gui = _FakePyAutoGUI(window_open=True, error_on_write_contains="PG-0101")
    evidencias_dir = tmp_path / "evidencias"

    resumo = lancar_pagamentos_desktop(
        [
            {
                "id_pagamento": "PG-0101",
                "cnpj": "11.222.333/0001-81",
                "valor": "1250,00",
                "vencimento": "05/12/2026",
            },
            {
                "id_pagamento": "PG-0102",
                "cnpj": "22.333.444/0001-81",
                "valor": "830,40",
                "vencimento": "06/12/2026",
            },
        ],
        evidencias_dir,
        logging.getLogger("test_desktop_erro_modal"),
        gui=fake_gui,
        sleep_fn=lambda _: None,
    )

    assert resumo["total_aprovados"] == 2
    assert resumo["lancados"] == 1
    assert resumo["falhas"] == 1


def test_executar_desktop_integra_com_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    saida_dir = tmp_path / "saida"
    saida_dir.mkdir(parents=True)
    (saida_dir / "lote_resultado.csv").write_text(
        "lote,id_pagamento,cnpj,valor,vencimento,status\n"
        "lote_01,PG-0101,11.222.333/0001-81,1250.00,05/12/2026,APROVADO\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("SAIDA_DIR", str(saida_dir))
    monkeypatch.setenv("EVIDENCIAS_DIR", str(saida_dir / "evidencias"))
    settings = load_settings(env_path=tmp_path / ".env_none", override=True)

    fake_gui = _FakePyAutoGUI(window_open=True)
    monkeypatch.setattr("modules.desktop.pyautogui", fake_gui)

    resumo = executar_desktop(settings, logging.getLogger("test_exec_desktop"))
    assert resumo["lancados"] == 1
