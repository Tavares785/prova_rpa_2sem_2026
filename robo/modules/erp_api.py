"""Módulo de integração REST com API do ERP usando fila e retry (Aulas 12 e 13)."""

from __future__ import annotations

import csv
import logging
import queue
import threading
from pathlib import Path
from typing import Any, Callable

import openpyxl
import requests
from tenacity import RetryError, Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from config.settings import Settings
from modules.estado import load_state, save_state

ERP_CSV_COLUNAS = ("numero", "status", "id_erp", "tentativas")
DEFAULT_WORKERS = 2


class _RetryableERPError(Exception):
    """Exceção interna para erros transitórios (HTTP 503 ou falha de conexão)."""


def carregar_faturas_para_erp(relatorio_path: Path) -> list[dict[str, Any]]:
    """Lê a aba 'faturas' de relatorio_faturas.xlsx e retorna payloads para a API."""
    if not relatorio_path.exists():
        raise FileNotFoundError(
            f"Relatório de faturas não encontrado: {relatorio_path}. Execute 'faturas' antes."
        )

    wb = openpyxl.load_workbook(relatorio_path, read_only=True, data_only=True)
    try:
        if "faturas" not in wb.sheetnames:
            raise ValueError(f"Aba 'faturas' não encontrada em {relatorio_path}.")
        ws = wb["faturas"]
        rows = ws.iter_rows(values_only=True)
        header_raw = next(rows, None)
        if not header_raw:
            return []

        headers = [str(col).strip().lower() if col is not None else "" for col in header_raw]
        idx = {
            col: headers.index(col)
            for col in ("numero", "documento", "vencimento", "valor_brl")
        }

        faturas: list[dict[str, Any]] = []
        for row in rows:
            if row is None or len(row) <= max(idx.values()):
                continue
            numero = str(row[idx["numero"]] or "").strip()
            if not numero:
                continue
            faturas.append(
                {
                    "numero": numero,
                    "documento": str(row[idx["documento"]] or "").strip(),
                    "vencimento": str(row[idx["vencimento"]] or "").strip(),
                    "valor_brl": round(float(row[idx["valor_brl"]]), 2),
                }
            )
        return faturas
    finally:
        wb.close()


def _enviar_uma_fatura(
    payload: dict[str, Any],
    *,
    url: str,
    token: str,
    timeout: float,
    max_retries: int,
    post_fn: Callable[..., requests.Response],
    wait_strategy: Any,
    logger: logging.Logger,
) -> dict[str, Any]:
    """Envia uma fatura com retry exponencial apenas para 503 e falhas de rede."""
    numero = payload["numero"]
    headers = {"Authorization": f"Bearer {token}"}
    tentativas = 0

    def _attempt() -> dict[str, Any]:
        nonlocal tentativas
        tentativas += 1
        try:
            resp = post_fn(url, json=payload, headers=headers, timeout=timeout)
        except requests.RequestException as exc:
            logger.warning(
                "Erro de conexão ao enviar %s (tentativa %d/%d): %s",
                numero,
                tentativas,
                max_retries,
                exc,
            )
            raise _RetryableERPError(str(exc)) from exc

        if resp.status_code == 201:
            body = resp.json() if resp.content else {}
            id_erp = str(body.get("id_erp") or "")
            logger.info("Fatura %s lançada com sucesso (%s) em %d tentativa(s).", numero, id_erp, tentativas)
            return {"numero": numero, "status": "LANCADO", "id_erp": id_erp, "tentativas": tentativas}

        if resp.status_code == 409:
            body = resp.json() if resp.content else {}
            id_erp = str(body.get("id_erp") or "")
            logger.info("Fatura %s já lançada no ERP (HTTP 409) em %d tentativa(s).", numero, tentativas)
            return {"numero": numero, "status": "JA_LANCADO", "id_erp": id_erp, "tentativas": tentativas}

        if resp.status_code == 503:
            logger.warning(
                "ERP indisponível (503) para %s na tentativa %d/%d; aguardando retry.",
                numero,
                tentativas,
                max_retries,
            )
            raise _RetryableERPError("HTTP 503 Service Unavailable")

        logger.error(
            "Erro definitivo HTTP %d ao enviar fatura %s (sem retry).",
            resp.status_code,
            numero,
        )
        return {"numero": numero, "status": "FALHA", "id_erp": "", "tentativas": tentativas}

    retrying = Retrying(
        stop=stop_after_attempt(max(1, max_retries)),
        wait=wait_strategy,
        retry=retry_if_exception_type(_RetryableERPError),
        reraise=False,
    )

    try:
        return retrying(_attempt)
    except RetryError:
        logger.error(
            "Fatura %s falhou após %d tentativa(s) por instabilidade/conexão.",
            numero,
            tentativas,
        )
        return {"numero": numero, "status": "FALHA", "id_erp": "", "tentativas": tentativas}


def salvar_lancamentos_csv(saida_path: Path, registros: list[dict[str, Any]]) -> Path:
    """Salva robo/saida/lancamentos_erp.csv em UTF-8."""
    saida_path.parent.mkdir(parents=True, exist_ok=True)
    with open(saida_path, mode="w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=ERP_CSV_COLUNAS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(registros)
    return saida_path


def processar_lancamentos_erp(
    faturas: list[dict[str, Any]],
    settings: Settings,
    logger: logging.Logger,
    *,
    num_workers: int = DEFAULT_WORKERS,
    post_fn: Callable[..., requests.Response] | None = None,
    wait_strategy: Any = None,
) -> list[dict[str, Any]]:
    """Processa faturas via queue.Queue com workers paralelos e persistência em estado.json."""
    if not faturas:
        logger.info("Nenhuma fatura para enviar ao ERP.")
        return []

    worker_count = max(2, num_workers)
    envio_fn = requests.post if post_fn is None else post_fn
    backoff = (
        wait_exponential(multiplier=0.5, min=0.5, max=4.0)
        if wait_strategy is None
        else wait_strategy
    )

    state = load_state(settings.ESTADO_DIR)
    erp_state: dict[str, dict[str, Any]] = state.setdefault("erp_lancados", {})

    fila: queue.Queue[tuple[int, dict[str, Any]] | None] = queue.Queue()
    resultados: dict[int, dict[str, Any]] = {}
    lock = threading.Lock()

    for idx, fatura in enumerate(faturas):
        fila.put((idx, fatura))
    for _ in range(worker_count):
        fila.put(None)

    def _worker() -> None:
        while True:
            item = fila.get()
            try:
                if item is None:
                    return
                idx, payload = item
                numero = payload["numero"]

                with lock:
                    previo = erp_state.get(numero)
                if previo is not None:
                    res = {
                        "numero": numero,
                        "status": "JA_LANCADO",
                        "id_erp": str(previo.get("id_erp") or ""),
                        "tentativas": 0,
                    }
                    logger.info("Fatura %s retomada do estado (JA_LANCADO, tentativas=0).", numero)
                    with lock:
                        resultados[idx] = res
                    continue

                res = _enviar_uma_fatura(
                    payload,
                    url=settings.lacamento,
                    token=settings.TOKEN_API,
                    timeout=settings.TIMEOUT_SEGUNDOS,
                    max_retries=settings.MAX_RETRIES,
                    post_fn=envio_fn,
                    wait_strategy=backoff,
                    logger=logger,
                )

                with lock:
                    resultados[idx] = res
                    if res["status"] in {"LANCADO", "JA_LANCADO"}:
                        erp_state[numero] = {
                            "status": res["status"],
                            "id_erp": res["id_erp"],
                        }
                        save_state(settings.ESTADO_DIR, state)
            finally:
                fila.task_done()

    threads = [
        threading.Thread(target=_worker, name=f"ERPWorker-{i + 1}", daemon=True)
        for i in range(worker_count)
    ]
    for t in threads:
        t.start()

    fila.join()
    for t in threads:
        t.join()

    return [resultados[i] for i in range(len(faturas))]


def executar_erp(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Lê relatorio_faturas.xlsx, envia à API do ERP e gera lancamentos_erp.csv."""
    relatorio_path = settings.SAIDA_DIR / "relatorio_faturas.xlsx"
    saida_path = settings.SAIDA_DIR / "lancamentos_erp.csv"

    faturas = carregar_faturas_para_erp(relatorio_path)
    resultados = processar_lancamentos_erp(faturas, settings, logger)
    salvar_lancamentos_csv(saida_path, resultados)

    por_status: dict[str, int] = {}
    for item in resultados:
        st = item["status"]
        por_status[st] = por_status.get(st, 0) + 1

    logger.info(
        "Lançamentos ERP salvos em %s: %d itens (%s)",
        saida_path.name,
        len(resultados),
        por_status,
    )
    return {
        "arquivo_saida": str(saida_path),
        "total_faturas": len(resultados),
        "por_status": por_status,
    }
