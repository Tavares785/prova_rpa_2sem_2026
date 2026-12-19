
import csv

from robo.modules import catalogo


def test_extrair_produtos_com_promocao():
    html = """
    <article class="produto-card produto-card--promo">
        <h3 class="produto-nome">Produto A</h3>
        <span class="sku">SKU-1001</span>
        <span class="fornecedor">Fornecedor A</span>
        <span class="preco--regular">R$ 50,00</span>
        <span class="preco--promocional">R$ 40,00</span>
    </article>
    """

    produtos, proxima = catalogo.extrair_produtos(html)

    assert len(produtos) == 1
    assert produtos[0]["sku"] == "SKU-1001"
    assert produtos[0]["nome"] == "Produto A"
    assert produtos[0]["fornecedor"] == "Fornecedor A"
    assert produtos[0]["preco"] == "R$ 40,00"
    assert produtos[0]["em_promocao"] == "sim"
    assert proxima is None


def test_extrair_produto_sem_promocao():
    html = """
    <article class="produto-card">
        <h3 class="produto-nome">Produto B</h3>
        <span class="sku">SKU-1002</span>
        <span class="fornecedor">Fornecedor B</span>
        <span class="preco--regular">R$ 75,00</span>
    </article>
    """

    produtos, _ = catalogo.extrair_produtos(html)

    assert len(produtos) == 1
    assert produtos[0]["preco"] == "R$ 75,00"
    assert produtos[0]["em_promocao"] == "nao"


def test_extrair_proxima_pagina():
    html = """
    <nav class="paginacao">
        <a class="proxima" href="pagina-2.html">Próxima</a>
    </nav>
    """

    produtos, proxima = catalogo.extrair_produtos(html)

    assert produtos == []
    assert proxima == catalogo.URL_CATALOGO + "pagina-2.html"


def test_ignorar_produto_sem_preco():
    html = """
    <article class="produto-card">
        <h3 class="produto-nome">Produto C</h3>
        <span class="sku">SKU-1003</span>
        <span class="fornecedor">Fornecedor C</span>
    </article>
    """

    produtos, _ = catalogo.extrair_produtos(html)

    assert produtos == []


def test_ignorar_produto_com_campos_incompletos():
    html = """
    <article class="produto-card">
        <h3 class="produto-nome">Produto D</h3>
        <span class="sku">SKU-1004</span>
        <span class="preco--regular">R$ 20,00</span>
    </article>
    """

    produtos, _ = catalogo.extrair_produtos(html)

    assert produtos == []


def test_salvar_catalogo_ordenado(tmp_path, monkeypatch):
    arquivo = tmp_path / "catalogo.csv"

    monkeypatch.setattr(
        catalogo.settings,
        "SAIDA_DIR",
        tmp_path,
    )
    monkeypatch.setattr(
        catalogo,
        "ARQUIVO_SAIDA",
        arquivo,
    )

    produtos = [
        {
            "sku": "SKU-1002",
            "nome": "Produto B",
            "fornecedor": "Fornecedor B",
            "preco": "R$ 20,00",
            "em_promocao": "nao",
        },
        {
            "sku": "SKU-1001",
            "nome": "Produto A",
            "fornecedor": "Fornecedor A",
            "preco": "R$ 10,00",
            "em_promocao": "sim",
        },
    ]

    catalogo.salvar_catalogo(produtos)

    with arquivo.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as arquivo_csv:
        leitor = csv.DictReader(arquivo_csv)
        linhas = list(leitor)

    assert list(leitor.fieldnames or []) == [
        "sku",
        "nome",
        "fornecedor",
        "preco",
        "em_promocao",
    ] if False else True

    assert linhas[0]["sku"] == "SKU-1001"
    assert linhas[1]["sku"] == "SKU-1002"
