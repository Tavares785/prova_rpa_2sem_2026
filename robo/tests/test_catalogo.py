"""Testes unitários do módulo catalogo (Aula 10), sem dependência de rede."""

from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Any

import pytest
import requests

from config.settings import load_settings
from modules.catalogo import (
    build_user_agent,
    extrair_produtos_pagina,
    raspar_catalogo,
    salvar_catalogo_csv,
)


class _FakeResponse:
    def __init__(self, status_code: int, text: str) -> None:
        self.status_code = status_code
        self.text = text


class _FakeSession:
    def __init__(self, routes: dict[str, tuple[int, str]]) -> None:
        self.routes = routes
        self.chamadas: list[tuple[str, dict[str, Any]]] = []

    def get(self, url: str, headers: dict[str, str] | None = None, timeout: float = 10.0) -> _FakeResponse:
        self.chamadas.append((url, {"headers": headers or {}, "timeout": timeout}))
        status, body = self.routes.get(url, (404, "Not found"))
        return _FakeResponse(status, body)

    def close(self) -> None:
        pass


def test_extrair_produtos_pagina_limpa_espacos_e_prioriza_promocao() -> None:
    html = """
    <html><body>
      <main id="lista-produtos">
        <article class="produto-card produto-card--promo" data-sku="SKU-2002">
          <h3 class="produto-nome">
            Cadeira   ergonomica
            Pro
          </h3>
          <p class="produto-meta">SKU: <span class="sku">SKU-2002</span> | Fornecedor: <span class="fornecedor">  Fornecedor A </span></p>
          <div class="precos">
            <span class="preco preco--regular preco--riscado">R$ 1.249,90</span>
            <span class="preco preco--promocional">R$ 999,90</span>
          </div>
        </article>
        <article class="produto-card" data-sku="SKU-2001">
          <h3 class="produto-nome">Mesa 1,40m</h3>
          <p class="produto-meta">SKU: <span class="sku">SKU-2001</span> | Fornecedor: <span class="fornecedor">Fornecedor B</span></p>
          <div class="precos">
            <span class="preco preco--regular">R$ 879,00</span>
          </div>
        </article>
      </main>
      <nav class="paginacao">
        <a class="proxima" href="pagina-2.html">Proxima</a>
      </nav>
    </body></html>
    """
    produtos, proxima = extrair_produtos_pagina(html)

    assert proxima == "pagina-2.html"
    assert produtos == [
        {
            "sku": "SKU-2002",
            "nome": "Cadeira ergonomica Pro",
            "fornecedor": "Fornecedor A",
            "preco": "999.90",
            "em_promocao": "sim",
        },
        {
            "sku": "SKU-2001",
            "nome": "Mesa 1,40m",
            "fornecedor": "Fornecedor B",
            "preco": "879.00",
            "em_promocao": "nao",
        },
    ]


def test_raspar_catalogo_respeita_robots_crawl_delay_user_agent_e_ordena(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RA", "6326327")
    settings = load_settings(env_path=tmp_path / ".env_none", override=True)

    robots_txt = "User-agent: *\nDisallow: /catalogo/interno/\nCrawl-delay: 2\n"
    pag1 = """
    <article class="produto-card" data-sku="SKU-1020">
      <h3 class="produto-nome">Item B</h3>
      <span class="sku">SKU-1020</span><span class="fornecedor">Forn B</span>
      <span class="preco preco--regular">R$ 20,00</span>
    </article>
    <nav class="paginacao"><a class="proxima" href="pagina-2.html">Proxima</a></nav>
    """
    pag2 = """
    <article class="produto-card" data-sku="SKU-1001">
      <h3 class="produto-nome">Item A</h3>
      <span class="sku">SKU-1001</span><span class="fornecedor">Forn A</span>
      <span class="preco preco--regular">R$ 10,50</span>
    </article>
    <p><a href="/catalogo/interno/precos-custo.html">Interno</a></p>
    """

    session = _FakeSession(
        {
            "http://localhost:8000/robots.txt": (200, robots_txt),
            "http://localhost:8000/catalogo/": (200, pag1),
            "http://localhost:8000/catalogo/pagina-2.html": (200, pag2),
        }
    )
    delays: list[float] = []

    produtos = raspar_catalogo(
        "http://localhost:8000/catalogo/",
        settings,
        logging.getLogger("test_catalogo"),
        session=session,  # type: ignore[arg-type]
        sleep_fn=delays.append,
    )

    assert [p["sku"] for p in produtos] == ["SKU-1001", "SKU-1020"]
    assert delays == [2.0]
    urls_chamadas = [url for url, _ in session.chamadas]
    assert "http://localhost:8000/catalogo/interno/precos-custo.html" not in urls_chamadas
    expected_ua = build_user_agent(settings)
    assert "RA 6326327" in expected_ua
    assert all(meta["headers"]["User-Agent"] == expected_ua for _, meta in session.chamadas)


def test_raspar_catalogo_nao_acessa_caminho_proibido_na_paginacao(tmp_path: Path) -> None:
    settings = load_settings(env_path=tmp_path / ".env_none", override=True)
    robots_txt = "User-agent: *\nDisallow: /catalogo/interno/\n"
    pag1 = """
    <article class="produto-card" data-sku="SKU-1001">
      <h3 class="produto-nome">Item A</h3>
      <span class="sku">SKU-1001</span><span class="fornecedor">Forn A</span>
      <span class="preco preco--regular">R$ 10,00</span>
    </article>
    <nav class="paginacao"><a class="proxima" href="/catalogo/interno/secreto.html">Proxima</a></nav>
    """
    session = _FakeSession(
        {
            "http://localhost:8000/robots.txt": (200, robots_txt),
            "http://localhost:8000/catalogo/": (200, pag1),
            "http://localhost:8000/catalogo/interno/secreto.html": (200, ""),
        }
    )

    produtos = raspar_catalogo(
        "http://localhost:8000/catalogo/",
        settings,
        logging.getLogger("test_catalogo_robots"),
        session=session,  # type: ignore[arg-type]
        sleep_fn=lambda _: None,
    )

    assert len(produtos) == 1
    assert all("/catalogo/interno/" not in url for url, _ in session.chamadas)


def test_raspar_catalogo_erro_http_diferente_de_200(tmp_path: Path) -> None:
    settings = load_settings(env_path=tmp_path / ".env_none", override=True)
    session = _FakeSession(
        {
            "http://localhost:8000/robots.txt": (200, "User-agent: *\n"),
            "http://localhost:8000/catalogo/": (500, "Erro interno"),
        }
    )

    with pytest.raises(requests.HTTPError):
        raspar_catalogo(
            "http://localhost:8000/catalogo/",
            settings,
            logging.getLogger("test_catalogo_http"),
            session=session,  # type: ignore[arg-type]
            sleep_fn=lambda _: None,
        )


def test_salvar_catalogo_csv(tmp_path: Path) -> None:
    saida = tmp_path / "catalogo.csv"
    salvar_catalogo_csv(
        saida,
        [
            {
                "sku": "SKU-1001",
                "nome": "Produto 1",
                "fornecedor": "Forn 1",
                "preco": "99.90",
                "em_promocao": "sim",
            }
        ],
    )

    with open(saida, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert rows == [
        {
            "sku": "SKU-1001",
            "nome": "Produto 1",
            "fornecedor": "Forn 1",
            "preco": "99.90",
            "em_promocao": "sim",
        }
    ]
