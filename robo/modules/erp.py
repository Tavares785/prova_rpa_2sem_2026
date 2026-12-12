import csv
import logging
import os
import queue
import threading
import time
from pathlib import Path

import pandas as pd
import requests

from config.settings import Config
from modules.estado import carregar_estado, registrar_item


def _obter_token(cfg: Config) -> str:
    for attr in ("api_erp_token", "erp_token", "api_token", "token_erp"):
        val = getattr(cfg, attr, "")
        if val:
            return str(val)
    for env_key in ("API_ERP_TOKEN", "ERP_TOKEN", "API_TOKEN"):
        val = os.getenv(env_key, "")
        if val:
            return val
    return ""


def _enviar_com_retry(
    url: str,
    payload: dict,
    headers: dict,
    timeout: float,
    max_retries: int,
) -> tuple[int, dict, int]:
    """Envia lançamento repetindo apenas em 503 ou erro de conexão/timeout."""
    total_tentativas = max(1, int(max_retries))
    ultimo_erro: Exception | None = None

    for tentativa in range(1, total_tentativas + 1):
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as exc:
            ultimo_erro = exc
            if tentativa < total_tentativas:
                time.sleep(min(2 ** (tentativa - 1), 6))
                continue
            raise RuntimeError(f"Erro de conexão após {tentativa} tentativas: {exc}") from exc

        if resp.status_code == 503:
            ultimo_erro = RuntimeError(f"Status 503: {resp.text}")
            if tentativa < total_tentativas:
                time.sleep(min(2 ** (tentativa - 1), 6))
                continue
            raise ultimo_erro

        if resp.status_code == 409:
            dados = resp.json() if resp.content else {}
            return 409, dados, tentativa

        if resp.status_code in (400, 401) or resp.status_code >= 400:
            raise RuntimeError(f"Status HTTP {resp.status_code}: {resp.text}")

        dados = resp.json() if resp.content else {}
        return resp.status_code, dados, tentativa

    raise ultimo_erro or RuntimeError("Falha desconhecida no envio ao ERP")


def executar_erp(cfg: Config, logger: logging.Logger) -> Path:
    faturas_xlsx = cfg.saida_dir / "relatorio_faturas.xlsx"
    if not faturas_xlsx.exists():
        raise FileNotFoundError("Rode 'python main.py faturas' antes de rodar o ERP.")

    estado_path = cfg.estado_file
    estado = carregar_estado(estado_path)

    df = pd.read_excel(faturas_xlsx, sheet_name="faturas", dtype=str)
    fila: queue.Queue[dict] = queue.Queue()
    for _, row in df.iterrows():
        fila.put(row.to_dict())

    api_url = getattr(cfg, "api_erp_url", "http://localhost:8000/api/erp/lancamentos")
    max_retries = int(getattr(cfg, "max_retries", 3))
    token = _obter_token(cfg)
    headers = {"Authorization": f"Bearer {token}"}
    resultados: list[dict] = []
    lock = threading.Lock()

    def worker() -> None:
        while True:
            try:
                item = fila.get_nowait()
            except queue.Empty:
                return

            numero = str(item["numero"])
            try:
                with lock:
                    existente = estado.setdefault("erp", {}).get(numero)

                if existente is not None:
                    id_erp = existente.get("id_erp", "") if isinstance(existente, dict) else ""
                    logger.info("ERP | %s já lançado (idempotência), pulando.", numero)
                    with lock:
                        resultados.append(
                            {
                                "numero": numero,
                                "status": "JA_LANCADO",
                                "id_erp": id_erp,
                                "tentativas": 0,
                            }
                        )
                    continue

                payload = {
                    "numero": numero,
                    "documento": str(item["documento"]),
                    "vencimento": str(item["vencimento"]),
                    "valor_brl": round(float(item["valor_brl"]), 2),
                }
                status_code, resp, tentativas = _enviar_com_retry(
                    api_url,
                    payload,
                    headers,
                    cfg.timeout_segundos,
                    max_retries,
                )

                id_erp = resp.get("id_erp", "") if isinstance(resp, dict) else ""
                if status_code == 409:
                    logger.warning("ERP | %s já existia no servidor (409).", numero)
                    status_str = "JA_LANCADO"
                else:
                    logger.info("ERP | %s lançado com sucesso (id_erp=%s).", numero, id_erp)
                    status_str = "LANCADO"

                with lock:
                    registrar_item(estado_path, estado, "erp", numero, resp)
                    resultados.append(
                        {
                            "numero": numero,
                            "status": status_str,
                            "id_erp": id_erp,
                            "tentativas": tentativas,
                        }
                    )
            except Exception as exc:
                logger.error("ERP | Falha definitiva em %s: %s", numero, exc)
                with lock:
                    resultados.append(
                        {
                            "numero": numero,
                            "status": "FALHA",
                            "id_erp": "",
                            "tentativas": max_retries,
                        }
                    )
            finally:
                fila.task_done()

    threads = [threading.Thread(target=worker, name=f"ERPWorker-{i + 1}") for i in range(3)]
    for t in threads:
        t.start()

    fila.join()
    for t in threads:
        t.join()

    cfg.saida_dir.mkdir(parents=True, exist_ok=True)
    destino = cfg.saida_dir / "lancamentos_erp.csv"
    with destino.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["numero", "status", "id_erp", "tentativas"])
        writer.writeheader()
        writer.writerows(sorted(resultados, key=lambda x: x["numero"]))
    return destino