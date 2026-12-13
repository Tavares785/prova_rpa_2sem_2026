"""Módulo de raspagem do catálogo de preços (Aula 10)."""

from __future__ import annotations

import csv
import logging
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from config.settings import Settings
from modules.lote import normalizar_valor

CATALOGO_COLUNAS = ("sku", "nome", "fornecedor", "preco", "em_promocao")


def build_user_agent(settings: Settings) -> str:
    """Monta User-Agent identificando o robô e o RA do aluno."""
    return f"ContaFacilBot/1.0 ({settings.BOT_NAME}; RA {settings.RA})"


def _limpar_espacos(texto: str) -> str:
    """Remove espaços extras e quebras de linha preservando um espaço entre palavras."""
    return " ".join(texto.split())


def carregar_robots(
    base_url: str,
    session: requests.Session,
    user_agent: str,
    timeout: float,
    logger: logging.Logger,
) -> tuple[RobotFileParser, float]:
    """Lê e interpreta o /robots.txt do servidor alvo."""
    robots_url = urljoin(base_url, "/robots.txt")
    rp = RobotFileParser()
    rp.set_url(robots_url)

    resp = session.get(robots_url, headers={"User-Agent": user_agent}, timeout=timeout)
    if resp.status_code == 200:
        rp.parse(resp.text.splitlines())
    elif resp.status_code == 404:
        logger.warning("robots.txt não encontrado em %s (status 404); seguindo sem restrições.", robots_url)
        rp.parse([])
    else:
        raise requests.HTTPError(
            f"Falha ao obter robots.txt ({robots_url}): status HTTP {resp.status_code}",
            response=resp,
        )

    delay_raw = rp.crawl_delay(user_agent)
    crawl_delay = float(delay_raw) if delay_raw is not None else 0.0
    logger.info("robots.txt carregado de %s (Crawl-delay=%ss).", robots_url, crawl_delay)
    return rp, crawl_delay


def extrair_produtos_pagina(html: str) -> tuple[list[dict[str, str]], str | None]:
    """Extrai os cards de produtos e o href do link 'Próxima' de uma página HTML."""
    soup = BeautifulSoup(html, "html.parser")
    produtos: list[dict[str, str]] = []

    for card in soup.select("article.produto-card"):
        sku_el = card.select_one(".sku")
        sku = _limpar_espacos(sku_el.get_text()) if sku_el else str(card.get("data-sku", "")).strip()

        nome_el = card.select_one(".produto-nome")
        nome = _limpar_espacos(nome_el.get_text()) if nome_el else ""

        forn_el = card.select_one(".fornecedor")
        fornecedor = _limpar_espacos(forn_el.get_text()) if forn_el else ""

        promo_el = card.select_one(".preco--promocional")
        reg_el = card.select_one(".preco--regular")

        promo_txt = _limpar_espacos(promo_el.get_text()) if promo_el else ""
        reg_txt = _limpar_espacos(reg_el.get_text()) if reg_el else ""

        if promo_txt:
            em_promocao = "sim"
            preco_bruto = promo_txt
        else:
            em_promocao = "nao"
            preco_bruto = reg_txt

        preco_num = normalizar_valor(preco_bruto)
        if preco_num is None:
            raise ValueError(f"Preço inválido para SKU {sku!r}: {preco_bruto!r}")

        produtos.append(
            {
                "sku": sku,
                "nome": nome,
                "fornecedor": fornecedor,
                "preco": f"{preco_num:.2f}",
                "em_promocao": em_promocao,
            }
        )

    proxima_el = soup.select_one("nav.paginacao a.proxima") or soup.select_one("a.proxima")
    proxima_href = None
    if proxima_el is not None and proxima_el.has_attr("href"):
        href_val = str(proxima_el["href"]).strip()
        if href_val:
            proxima_href = href_val

    return produtos, proxima_href


def raspar_catalogo(
    base_url: str,
    settings: Settings,
    logger: logging.Logger,
    *,
    session: requests.Session | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict[str, str]]:
    """Percorre todas as páginas do catálogo respeitando robots.txt e Crawl-delay."""
    user_agent = build_user_agent(settings)
    timeout = settings.TIMEOUT_SEGUNDOS
    own_session = session is None
    http = session if session is not None else requests.Session()

    try:
        rp, crawl_delay = carregar_robots(base_url, http, user_agent, timeout, logger)

        produtos: list[dict[str, str]] = []
        visitadas: set[str] = set()
        atual_url: str | None = base_url
        pagina_num = 0

        while atual_url is not None:
            if atual_url in visitadas:
                logger.warning("URL repetida detectada na paginação (%s); encerrando.", atual_url)
                break
            visitadas.add(atual_url)

            if not rp.can_fetch(user_agent, atual_url):
                logger.warning("Acesso bloqueado pelo robots.txt para %s; ignorando.", atual_url)
                break

            if pagina_num > 0 and crawl_delay > 0:
                logger.info("Respeitando Crawl-delay de %.1fs antes de acessar %s", crawl_delay, atual_url)
                sleep_fn(crawl_delay)

            resp = http.get(atual_url, headers={"User-Agent": user_agent}, timeout=timeout)
            if resp.status_code != 200:
                raise requests.HTTPError(
                    f"Status inesperado {resp.status_code} ao acessar {atual_url}",
                    response=resp,
                )

            pagina_num += 1
            itens, proxima_href = extrair_produtos_pagina(resp.text)
            produtos.extend(itens)
            logger.info("Página %d (%s): %d produtos extraídos.", pagina_num, atual_url, len(itens))

            if proxima_href:
                proxima_url = urljoin(atual_url, proxima_href)
                if not rp.can_fetch(user_agent, proxima_url):
                    logger.warning("Próxima página bloqueada pelo robots.txt: %s", proxima_url)
                    break
                atual_url = proxima_url
            else:
                atual_url = None

        produtos.sort(key=lambda item: item["sku"])
        return produtos
    finally:
        if own_session:
            http.close()


def salvar_catalogo_csv(saida_path: Path, produtos: list[dict[str, str]]) -> Path:
    """Salva robo/saida/catalogo.csv em UTF-8 ordenado por SKU."""
    saida_path.parent.mkdir(parents=True, exist_ok=True)
    with open(saida_path, mode="w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CATALOGO_COLUNAS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(produtos)
    return saida_path


def executar_catalogo(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Executa a raspagem do catálogo e salva robo/saida/catalogo.csv."""
    saida_path = settings.SAIDA_DIR / "catalogo.csv"
    produtos = raspar_catalogo(settings.URL_CATAL, settings, logger)
    salvar_catalogo_csv(saida_path, produtos)

    qtd_promo = sum(1 for p in produtos if p["em_promocao"] == "sim")
    logger.info(
        "Catálogo salvo em %s: %d produtos (%d em promoção).",
        saida_path.name,
        len(produtos),
        qtd_promo,
    )
    return {
        "arquivo_saida": str(saida_path),
        "total_produtos": len(produtos),
        "em_promocao": qtd_promo,
    }
