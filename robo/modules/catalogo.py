
import csv
import logging
import time
from pathlib import Path
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from robo.config import settings


logger = logging.getLogger(__name__)

URL_CATALOGO = f"{settings.PORTAL_URL}/catalogo/"
USER_AGENT = (
    f"{settings.BOT_NAME}/1.0 "
    f"(RA {settings.RA})"
)

ARQUIVO_SAIDA = settings.SAIDA_DIR / "catalogo.csv"


def consultar_permissao(
    url: str,
    robots: RobotFileParser,
) -> bool:
    """Verifica se o acesso à URL é permitido pelo robots.txt."""
    permitido = robots.can_fetch(USER_AGENT, url)

    if not permitido:
        logger.warning("Acesso bloqueado pelo robots.txt: %s", url)

    return permitido


def obter_preco(elemento) -> str:
    """Retorna o preço promocional, se existir; caso contrário, o regular."""
    promocional = elemento.select_one(".preco--promocional")

    if promocional:
        return promocional.get_text(strip=True)

    regular = elemento.select_one(".preco--regular")

    if regular:
        return regular.get_text(strip=True)

    raise ValueError("Produto sem preço disponível")


def extrair_produtos(html: str) -> tuple[list[dict], str | None]:
    """Extrai os produtos e o endereço da próxima página."""
    soup = BeautifulSoup(html, "html.parser")
    produtos = []

    for card in soup.select("article.produto-card"):
        sku = card.select_one(".sku")
        nome = card.select_one(".produto-nome")
        fornecedor = card.select_one(".fornecedor")

        if not all((sku, nome, fornecedor)):
            logger.warning("Produto com campos incompletos ignorado")
            continue

        try:
            preco = obter_preco(card)
        except ValueError as erro:
            logger.warning("%s: %s", erro, sku.get_text(strip=True))
            continue

        produtos.append(
            {
                "sku": sku.get_text(strip=True),
                "nome": nome.get_text(" ", strip=True),
                "fornecedor": fornecedor.get_text(strip=True),
                "preco": preco,
                "em_promocao": (
                    "sim"
                    if card.select_one(".preco--promocional")
                    else "nao"
                ),
            }
        )

    proxima = soup.select_one("a.proxima")
    proxima_url = (
        urljoin(URL_CATALOGO, proxima["href"])
        if proxima and proxima.get("href")
        else None
    )

    return produtos, proxima_url


def salvar_catalogo(produtos: list[dict]) -> None:
    """Salva os produtos em CSV ordenados pelo SKU."""
    settings.SAIDA_DIR.mkdir(parents=True, exist_ok=True)

    produtos.sort(key=lambda produto: produto["sku"])

    with ARQUIVO_SAIDA.open(
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as arquivo:
        campos = [
            "sku",
            "nome",
            "fornecedor",
            "preco",
            "em_promocao",
        ]

        escritor = csv.DictWriter(
            arquivo,
            fieldnames=campos,
        )

        escritor.writeheader()
        escritor.writerows(produtos)


def processar_catalogo() -> bool:
    """Percorre o catálogo respeitando as regras do robots.txt."""
    robots_url = urljoin(URL_CATALOGO, "/robots.txt")

    sessao = requests.Session()
    sessao.headers.update(
        {"User-Agent": USER_AGENT}
    )

    try:
        resposta_robots = sessao.get(
            robots_url,
            timeout=settings.TIMEOUT_SEGUNDOS,
        )
        resposta_robots.raise_for_status()

        robots = RobotFileParser()
        robots.set_url(robots_url)
        robots.parse(resposta_robots.text.splitlines())

        url_atual = URL_CATALOGO
        produtos = []
        visitadas = set()

        while url_atual:
            if url_atual in visitadas:
                logger.error("Paginação repetida detectada: %s", url_atual)
                break

            visitadas.add(url_atual)

            if not consultar_permissao(url_atual, robots):
                break

            resposta = sessao.get(
                url_atual,
                timeout=settings.TIMEOUT_SEGUNDOS,
            )

            if resposta.status_code != 200:
                logger.error(
                    "Falha ao acessar catálogo: HTTP %s",
                    resposta.status_code,
                )
                return False

            itens, proxima = extrair_produtos(resposta.text)
            produtos.extend(itens)

            logger.info(
                "Página processada: %s produto(s)",
                len(itens),
            )

            url_atual = proxima

            if url_atual:
                time.sleep(1)

        if not produtos:
            logger.warning("Nenhum produto foi encontrado")
            return False

        salvar_catalogo(produtos)

        logger.info(
            "Catálogo salvo em %s (%s produtos)",
            ARQUIVO_SAIDA,
            len(produtos),
        )

        return True

    except requests.RequestException:
        logger.exception("Erro de comunicação ao consultar catálogo")
        return False

    except OSError:
        logger.exception("Erro ao salvar o catálogo")
        return False

    finally:
        sessao.close()
