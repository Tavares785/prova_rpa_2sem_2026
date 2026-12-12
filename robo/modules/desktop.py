import csv
import logging
import time
from pathlib import Path

import pyautogui

from config.settings import Config
from modules.estado import carregar_estado, registrar_item

TERMOS_TITULO_ERP = ("erp", "contafacil", "contafácil", "legado")
TERMOS_JANELA_ERRO = ("erro", "error", "aviso", "falha", "atenção", "atencao")
TERMOS_IGNORAR_JANELA = ("visual studio code", "powershell", "cmd.exe", "terminal")


def _formatar_valor_desktop(valor: str) -> str:
    num = float(str(valor).replace("R$", "").replace(",", ".").strip())
    return f"{num:.2f}".replace(".", ",")


def _localizar_janela_erp():
    for win in pyautogui.getAllWindows():
        titulo = (win.title or "").strip().lower()
        if not titulo:
            continue
        if any(ign in titulo for ign in TERMOS_IGNORAR_JANELA):
            continue
        if any(termo in titulo for termo in TERMOS_TITULO_ERP):
            if not any(err in titulo for err in TERMOS_JANELA_ERRO):
                return win
    return None


def _detectar_janela_erro() -> str | None:
    ativa = pyautogui.getActiveWindow()
    if ativa and ativa.title:
        titulo_norm = ativa.title.strip().lower()
        if any(err in titulo_norm for err in TERMOS_JANELA_ERRO):
            return ativa.title.strip()
    return None


def executar_desktop(cfg: Config, logger: logging.Logger) -> Path:
    lote_csv = cfg.saida_dir / "lote_resultado.csv"
    if not lote_csv.exists():
        raise FileNotFoundError("Rode 'python main.py lote' antes de rodar o desktop.")

    estado_path = cfg.estado_file
    estado = carregar_estado(estado_path)

    with lote_csv.open("r", encoding="utf-8") as f:
        aprovados = [r for r in csv.DictReader(f) if r.get("status") == "APROVADO"]

    desktop_estado = estado.setdefault("desktop", {})
    pendentes = [item for item in aprovados if item["id_pagamento"] not in desktop_estado]
    resultados: list[dict[str, str]] = []
    total_lancados = 0

    if not pendentes:
        logger.info("Desktop | Todos os pagamentos aprovados já foram lançados (idempotência).")
        for item in aprovados:
            resultados.append({"id_pagamento": item["id_pagamento"], "status": "JA_LANCADO"})
    else:
        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.15

        janela = _localizar_janela_erp()
        if janela is None:
            msg = "Janela do ERP Desktop não encontrada. Abra o ERP antes de executar este módulo."
            logger.error("Desktop | %s", msg)
            raise RuntimeError(msg)

        if janela.isMinimized:
            janela.restore()
        janela.activate()
        time.sleep(0.5)
        logger.info("Desktop | Janela '%s' localizada e ativada.", janela.title)

        evidencias_dir = cfg.saida_dir / "evidencias"
        evidencias_dir.mkdir(parents=True, exist_ok=True)
        pyautogui.screenshot(str(evidencias_dir / "antes_primeiro_lancamento.png"))
        logger.info("Desktop | Evidência inicial salva em %s", evidencias_dir / "antes_primeiro_lancamento.png")

        for item in aprovados:
            id_pag = item["id_pagamento"]
            if id_pag in desktop_estado:
                resultados.append({"id_pagamento": id_pag, "status": "JA_LANCADO"})
                continue

            valor_fmt = _formatar_valor_desktop(item["valor"])

            pyautogui.write(id_pag, interval=0.02)
            pyautogui.press("tab")
            pyautogui.write(item["cnpj"], interval=0.02)
            pyautogui.press("tab")
            pyautogui.write(valor_fmt, interval=0.02)
            pyautogui.press("tab")
            pyautogui.write(item["vencimento"], interval=0.02)
            pyautogui.press("enter")
            time.sleep(0.4)

            titulo_erro = _detectar_janela_erro()
            if titulo_erro:
                logger.error("Desktop | Janela de erro '%s' detectada ao lançar %s.", titulo_erro, id_pag)
                pyautogui.screenshot(str(evidencias_dir / f"erro_{id_pag}.png"))
                pyautogui.press("enter")
                time.sleep(0.2)
                resultados.append({"id_pagamento": id_pag, "status": "ERRO"})
                continue

            registrar_item(
                estado_path,
                estado,
                "desktop",
                id_pag,
                {
                    "cnpj": item["cnpj"],
                    "valor": valor_fmt,
                    "vencimento": item["vencimento"],
                },
            )
            resultados.append({"id_pagamento": id_pag, "status": "LANCADO"})
            total_lancados += 1
            logger.info("Desktop | %s lançado no ERP Legado.", id_pag)

        time.sleep(0.3)
        pyautogui.screenshot(str(evidencias_dir / "depois_ultimo_lancamento.png"))
        logger.info("Desktop | Evidência final salva em %s", evidencias_dir / "depois_ultimo_lancamento.png")

    logger.info("Desktop | Total de registros lançados nesta execução: %d", total_lancados)
    print(f"Total de registros lançados no ERP Desktop: {total_lancados}")

    cfg.saida_dir.mkdir(parents=True, exist_ok=True)
    destino = cfg.saida_dir / "desktop_resultado.csv"
    with destino.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id_pagamento", "status"])
        w.writeheader()
        w.writerows(sorted(resultados, key=lambda x: x["id_pagamento"]))
    return destino