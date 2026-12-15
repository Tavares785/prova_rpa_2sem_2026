import csv
import logging
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from config.settings import Settings
from modules.estado import GerenciadorEstado
from modules.lote import formatar_cnpj, normalizar_data, normalizar_valor


def _ler_ids_gravados(csv_erp: Path) -> set[str]:
    if not csv_erp.exists():
        return set()
    with open(csv_erp, encoding="utf-8", newline="") as f:
        return {linha["id_pagamento"] for linha in csv.DictReader(f) if linha.get("id_pagamento")}


def _formatar_valor_desktop(valor_raw: Any) -> str | None:
    if isinstance(valor_raw, (int, float)):
        return f"{float(valor_raw):.2f}".replace(".", ",")
    num = normalizar_valor(str(valor_raw))
    if num is None:
        return None
    return f"{num:.2f}".replace(".", ",")


def processar_erp_desktop(
    lote_valido: list[dict[str, Any]],
    cfg: Settings,
    estado: GerenciadorEstado,
    logger: logging.Logger,
) -> list[dict[str, str]]:
    try:
        import pyautogui
    except Exception as exc:
        logger.warning(f"[Desktop] PyAutoGUI indisponivel neste ambiente (DISPLAY): {exc}")
        return []

    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.15

    raiz_repo = cfg.DIR_DADOS.parent
    csv_erp = raiz_repo / "sistema" / "registros" / "erp_desktop.csv"
    script_erp = raiz_repo / "sistema" / "erp_desktop.py"
    ja_gravados = _ler_ids_gravados(csv_erp)
    gravados_estado = set(estado.dados.get("desktop_lancados", []))

    proc = subprocess.Popen([sys.executable, str(script_erp)])
    time.sleep(1.5)

    resultados: list[dict[str, str]] = []
    try:
        for item in lote_valido:
            id_pag = str(item.get("id_pagamento", "")).strip()
            if not id_pag:
                continue

            if id_pag in gravados_estado or id_pag in ja_gravados:
                logger.info(f"[Desktop] {id_pag} ja registrado anteriormente (idempotencia).")
                resultados.append({"id_pagamento": id_pag, "status": "JA_REGISTRADO"})
                continue

            cnpj_fmt = formatar_cnpj(str(item.get("cnpj", item.get("documento", ""))))
            valor_fmt = _formatar_valor_desktop(item.get("valor", ""))
            venc_fmt = normalizar_data(str(item.get("vencimento", "")))

            valido = (
                bool(re.fullmatch(r"PG-\d{4}", id_pag))
                and bool(re.fullmatch(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", cnpj_fmt))
                and valor_fmt is not None
                and bool(re.fullmatch(r"\d{2}/\d{2}/\d{4}", venc_fmt))
            )
            if not valido:
                logger.warning(f"[Desktop] Dados invalidos ignorados para {id_pag}.")
                resultados.append({"id_pagamento": id_pag, "status": "DADOS_INVALIDOS"})
                continue

            campos_valores = [id_pag, cnpj_fmt, valor_fmt, venc_fmt]
            for idx, val in enumerate(campos_valores):
                pyautogui.hotkey("ctrl", "a")
                pyautogui.press("backspace")
                pyautogui.write(val, interval=0.02)
                if idx < len(campos_valores) - 1:
                    pyautogui.press("tab")

            pyautogui.press("return")
            time.sleep(0.4)

            ja_gravados = _ler_ids_gravados(csv_erp)
            if id_pag in ja_gravados:
                if id_pag not in estado.dados["desktop_lancados"]:
                    estado.dados["desktop_lancados"].append(id_pag)
                    estado.salvar()
                logger.info(f"[Desktop] {id_pag} gravado no ERP legado com sucesso.")
                resultados.append({"id_pagamento": id_pag, "status": "GRAVADO"})
            else:
                logger.warning(f"[Desktop] Falha ao confirmar gravacao de {id_pag}.")
                resultados.append({"id_pagamento": id_pag, "status": "FALHA_GRAVACAO"})
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()

    return resultados
