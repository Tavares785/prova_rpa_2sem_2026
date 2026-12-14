"""Módulo de lançamentos no ERP desktop via PyAutoGUI (Aulas 06 e 07)."""

from __future__ import annotations

import csv
import logging
import time
from pathlib import Path
from typing import Any, Callable

import pyautogui

from config.settings import Settings
from modules.lote import normalizar_data, normalizar_valor, validar_cnpj

ERP_WINDOW_TITLE = "ERP Legado - Contas a Pagar"
ERP_ERROR_WINDOW_TITLE = "ERP Legado - Erro"


def formatar_valor_erp(valor_str: str) -> str:
    """Converte valor monetário para o formato exigido pelo ERP desktop (1234,56)."""
    valor_num = normalizar_valor(valor_str)
    if valor_num is None or valor_num <= 0:
        raise ValueError(f"Valor inválido para lançamento no ERP: {valor_str!r}")
    return f"{valor_num:.2f}".replace(".", ",")


def carregar_pagamentos_aprovados(lote_resultado_path: Path) -> list[dict[str, str]]:
    """Lê lote_resultado.csv e retorna, em ordem, os registros com status APROVADO."""
    if not lote_resultado_path.exists():
        raise FileNotFoundError(
            f"Arquivo de resultado de lotes não encontrado: {lote_resultado_path}. Execute 'lote' antes."
        )

    aprovados: list[dict[str, str]] = []
    with open(lote_resultado_path, mode="r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            if (row.get("status") or "").strip() != "APROVADO":
                continue

            id_pagamento = (row.get("id_pagamento") or "").strip()
            cnpj_ok, cnpj_fmt = validar_cnpj(row.get("cnpj") or "")
            if not cnpj_ok:
                raise ValueError(f"CNPJ inválido no lote aprovado ({id_pagamento}): {row.get('cnpj')!r}")

            vencimento = normalizar_data(row.get("vencimento") or "")
            if vencimento is None:
                raise ValueError(
                    f"Vencimento inválido no lote aprovado ({id_pagamento}): {row.get('vencimento')!r}"
                )

            valor_erp = formatar_valor_erp(row.get("valor") or "")
            aprovados.append(
                {
                    "id_pagamento": id_pagamento,
                    "cnpj": cnpj_fmt,
                    "valor": valor_erp,
                    "vencimento": vencimento,
                }
            )
    return aprovados


def _localizar_e_ativar_erp(
    gui: Any,
    logger: logging.Logger,
    sleep_fn: Callable[[float], None],
) -> Any:
    """Localiza a janela do ERP pelo título, ativa-a e foca o campo ID do pagamento."""
    janelas = gui.getWindowsWithTitle(ERP_WINDOW_TITLE)
    if not janelas:
        raise RuntimeError(
            f"Janela '{ERP_WINDOW_TITLE}' não encontrada. Abra 'python sistema/erp_desktop.py' antes."
        )

    janela = janelas[0]
    try:
        if getattr(janela, "isMinimized", False):
            janela.restore()
        janela.activate()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Aviso ao ativar janela do ERP (%s); reforçando foco por clique.", exc)

    sleep_fn(0.4)
    _focar_campo_inicial(janela, gui, sleep_fn)
    return janela


def _focar_campo_inicial(janela: Any, gui: Any, sleep_fn: Callable[[float], None]) -> None:
    """Clica no campo 'ID do pagamento' usando a geometria fixa da janela do ERP."""
    left = getattr(janela, "left", None)
    top = getattr(janela, "top", None)
    width = getattr(janela, "width", None)
    height = getattr(janela, "height", None)
    if all(isinstance(v, (int, float)) for v in (left, top, width, height)) and width > 0 and height > 0:
        x = int(left + width * 0.58)
        y = int(top + height * 0.29)
        gui.click(x, y)
        sleep_fn(0.15)


def _limpar_formulario(janela: Any, gui: Any, sleep_fn: Callable[[float], None]) -> None:
    """Limpa os 4 campos do formulário caso um erro tenha mantido dados preenchidos."""
    _focar_campo_inicial(janela, gui, sleep_fn)
    for idx in range(4):
        gui.hotkey("ctrl", "a")
        gui.press("backspace")
        if idx < 3:
            gui.press("tab")
    _focar_campo_inicial(janela, gui, sleep_fn)


def _digitar_pagamento(
    pagamento: dict[str, str],
    gui: Any,
    sleep_fn: Callable[[float], None],
) -> None:
    """Preenche os 4 campos na ordem do TAB e submete com ENTER."""
    gui.hotkey("ctrl", "a")
    gui.press("backspace")
    gui.write(pagamento["id_pagamento"], interval=0.02)
    gui.press("tab")
    gui.write(pagamento["cnpj"], interval=0.02)
    gui.press("tab")
    gui.write(pagamento["valor"], interval=0.02)
    gui.press("tab")
    gui.write(pagamento["vencimento"], interval=0.02)
    gui.press("enter")
    sleep_fn(0.25)


def lancar_pagamentos_desktop(
    aprovados: list[dict[str, str]],
    evidencias_dir: Path,
    logger: logging.Logger,
    *,
    gui: Any | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Executa os lançamentos no ERP desktop via PyAutoGUI gerando evidências."""
    gui = pyautogui if gui is None else gui
    gui.FAILSAFE = True
    gui.PAUSE = 0.1

    janela = _localizar_e_ativar_erp(gui, logger, sleep_fn)

    if not aprovados:
        logger.info("Nenhum pagamento com status APROVADO encontrado para lançamento no ERP desktop.")
        return {"total_aprovados": 0, "lancados": 0, "falhas": 0, "evidencias": []}

    evidencias_dir.mkdir(parents=True, exist_ok=True)
    evidencia_antes = evidencias_dir / "antes_primeiro_lancamento.png"
    evidencia_depois = evidencias_dir / "depois_ultimo_lancamento.png"

    gui.screenshot(str(evidencia_antes))
    logger.info("Evidência inicial salva em %s", evidencia_antes)

    lancados = 0
    falhas = 0

    for pagamento in aprovados:
        id_pag = pagamento["id_pagamento"]
        _digitar_pagamento(pagamento, gui, sleep_fn)

        erros = gui.getWindowsWithTitle(ERP_ERROR_WINDOW_TITLE)
        if erros:
            falhas += 1
            logger.error("ERP exibiu janela de erro ao lançar %s; fechando alerta e seguindo.", id_pag)
            gui.press("enter")
            sleep_fn(0.2)
            _limpar_formulario(janela, gui, sleep_fn)
            continue

        lancados += 1
        logger.info("Pagamento %s lançado no ERP desktop.", id_pag)

    sleep_fn(0.3)
    gui.screenshot(str(evidencia_depois))
    logger.info("Evidência final salva em %s", evidencia_depois)

    return {
        "total_aprovados": len(aprovados),
        "lancados": lancados,
        "falhas": falhas,
        "evidencias": [str(evidencia_antes), str(evidencia_depois)],
    }


def executar_desktop(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Lança no ERP desktop todos os pagamentos APROVADO de lote_resultado.csv."""
    lote_resultado_path = settings.SAIDA_DIR / "lote_resultado.csv"
    aprovados = carregar_pagamentos_aprovados(lote_resultado_path)

    resumo = lancar_pagamentos_desktop(
        aprovados,
        settings.EVIDENCIAS_DIR,
        logger,
    )
    msg = (
        f"ERP desktop: {resumo['lancados']} registro(s) lançado(s) "
        f"(de {resumo['total_aprovados']} aprovado(s), falhas={resumo['falhas']})."
    )
    print(msg)
    logger.info(msg)
    return resumo
