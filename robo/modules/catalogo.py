import logging
import re
from typing import Any
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from config.settings import Settings


def _limpar_preco(texto: str) -> float:
    limpo = re.sub(r"[^0-9.,]", "", texto or "")
    if "," in limpo and "." in limpo:
        limpo = limpo.replace(".", "").replace(",", ".")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")
    try:
        return float(limpo)
    except ValueError:
        return 0.0


def raspar_catalogo(cfg: Settings, logger: logging.Logger) -> list[dict[str, Any]]:
    itens: list[dict[str, Any]] = []
    url_atual: str | None = cfg.CATALOGO_URL
    visitadas: set[str] = set()

    while url_atual and url_atual not in visitadas:
        visitadas.add(url_atual)
        resp = requests.get(url_atual, timeout=cfg.TIMEOUT_SEGUNDOS)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        for linha in soup.select("table tbody tr, .produto, .item-catalogo"):
            cols = [c.get_text(" ", strip=True) for c in linha.find_all(["td", "span", "h3", "p"])]
            if len(cols) >= 2:
                itens.append(
                    {
                        "codigo": cols[0],
                        "descricao": cols[1],
                        "preco": _limpar_preco(cols[-1]),
                        "origem": url_atual,
                    }
                )

        prox_link = None
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "interno/" in href or "precos-custo" in href:
                continue
            texto_a = a.get_text(strip=True).lower()
            if "proxima" in texto_a or "próxima" in texto_a or "next" in texto_a or "pagina-" in href:
                candidato = urljoin(url_atual, href)
                if candidato not in visitadas:
                    prox_link = candidato
                    break

        url_atual = prox_link

    logger.info(f"[Catalogo] {len(itens)} itens extraidos em {len(visitadas)} pagina(s).")
    return itens
