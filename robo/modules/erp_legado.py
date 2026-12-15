import logging
import time
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config.settings import Settings
from modules.estado import GerenciadorEstado


def criar_sessao_erp(cfg: Settings) -> requests.Session:
    sessao = requests.Session()
    sessao.headers.update(
        {
            "Authorization": f"Bearer {cfg.API_ERP_TOKEN}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
    )
    retry = Retry(
        total=cfg.MAX_RETRIES,
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "POST"],
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    sessao.mount("http://", adapter)
    sessao.mount("https://", adapter)
    return sessao


def lancar_faturas_erp(
    faturas_aprovadas: list[dict[str, Any]],
    cfg: Settings,
    estado: GerenciadorEstado,
    logger: logging.Logger,
) -> list[dict[str, Any]]:
    sessao = criar_sessao_erp(cfg)
    url_post = cfg.API_ERP_URL.rstrip("/")
    if not url_post.endswith("/lancamentos"):
        url_post = f"{url_post}/lancamentos"

    lancados_cache = estado.dados.setdefault("erp_lancados", {})
    resultados: list[dict[str, Any]] = []

    for fat in faturas_aprovadas:
        numero = fat["numero"]
        if numero in lancados_cache and lancados_cache[numero].get("protocolo"):
            prot = lancados_cache[numero]["protocolo"]
            logger.info(f"[ERP API] {numero} ja lancado anteriormente (protocolo={prot}).")
            resultados.append({**fat, "protocolo_erp": prot, "status_erp": "JA_LANCADO"})
            continue

        payload = {
            "numero": numero,
            "documento": fat["documento"],
            "razao_social": fat["razao_social"],
            "categoria": fat["categoria"],
            "emissao": fat["emissao"],
            "vencimento": fat["vencimento"],
            "moeda": fat["moeda"],
            "valor_original": fat["valor_original"],
            "valor_brl": fat["valor_brl"],
            "centro_custo": fat.get("centro_custo", "OPERACOES"),
            "protocolo_aprovacao": fat.get("protocolo_portal", ""),
        }

        sucesso = False
        for tentativa in range(1, cfg.MAX_RETRIES + 1):
            try:
                resp = sessao.post(url_post, json=payload, timeout=cfg.TIMEOUT_SEGUNDOS)
                if resp.status_code in (200, 201):
                    dados = resp.json()
                    prot = dados.get("id_erp") or dados.get("protocolo") or ""
                    lancados_cache[numero] = {"protocolo": prot}
                    estado.salvar()
                    logger.info(f"[ERP API] {numero} lancado com sucesso (protocolo={prot}).")
                    resultados.append({**fat, "protocolo_erp": prot, "status_erp": "LANCADO"})
                    sucesso = True
                    break
                if resp.status_code == 409:
                    logger.info(f"[ERP API] {numero} ja constava registrado no servidor ERP (409).")
                    resultados.append({**fat, "protocolo_erp": "JA_EXISTENTE_409", "status_erp": "JA_LANCADO"})
                    sucesso = True
                    break
                if resp.status_code == 401:
                    logger.error("[ERP API] Falha de autenticacao (401 - token invalido).")
                    break
                logger.warning(f"[ERP API] Tentativa {tentativa} para {numero} retornou HTTP {resp.status_code}.")
            except requests.RequestException as exc:
                logger.warning(f"[ERP API] Erro de rede na tentativa {tentativa} para {numero}: {exc}")
            time.sleep(0.5 * (2 ** (tentativa - 1)))

        if not sucesso:
            resultados.append({**fat, "protocolo_erp": "", "status_erp": "ERRO_API"})

    return resultados
