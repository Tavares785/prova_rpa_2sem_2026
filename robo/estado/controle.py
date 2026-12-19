
import json
import logging
import threading
from typing import Any

from robo.config import settings


logger = logging.getLogger(__name__)

ARQUIVO_ESTADO = (
    settings.BASE_DIR / "robo" / "estado" / "estado.json"
)

bloqueio = threading.RLock()


def carregar_estado() -> dict[str, Any]:
    """Carrega o estado salvo ou retorna uma estrutura vazia."""

    ARQUIVO_ESTADO.parent.mkdir(parents=True, exist_ok=True)

    if not ARQUIVO_ESTADO.exists():
        return {}

    try:
        with open(ARQUIVO_ESTADO, "r", encoding="utf-8") as arquivo:
            estado = json.load(arquivo)

        if not isinstance(estado, dict):
            raise ValueError("Formato de estado inválido.")

        return estado

    except (json.JSONDecodeError, OSError, ValueError):
        logger.exception("Não foi possível carregar o arquivo de estado.")
        raise


def salvar_estado(estado: dict[str, Any]) -> None:
    """Salva o estado em JSON."""

    ARQUIVO_ESTADO.parent.mkdir(parents=True, exist_ok=True)

    arquivo_temporario = ARQUIVO_ESTADO.with_suffix(".tmp")

    with bloqueio:
        with open(
            arquivo_temporario,
            "w",
            encoding="utf-8",
        ) as arquivo:
            json.dump(
                estado,
                arquivo,
                ensure_ascii=False,
                indent=4,
            )

        arquivo_temporario.replace(ARQUIVO_ESTADO)


def consultar_item(chave: str) -> dict[str, Any] | None:
    """Consulta o estado de um item."""

    with bloqueio:
        estado = carregar_estado()
        return estado.get(chave)


def registrar_item(
    chave: str,
    status: str,
    detalhes: dict[str, Any] | None = None,
) -> None:
    """Registra ou atualiza o estado de um item."""

    with bloqueio:
        estado = carregar_estado()

        estado[chave] = {
            "status": status,
            "detalhes": detalhes or {},
        }

        salvar_estado(estado)


def item_concluido(chave: str) -> bool:
    """Verifica se o item já foi concluído com sucesso."""

    item = consultar_item(chave)

    if not item:
        return False

    return item.get("status") in (
        "CONCLUIDO",
        "LANCADO",
        "JA_LANCADO",
    )


def limpar_estado() -> None:
    """Remove o estado salvo para permitir uma execução limpa."""

    with bloqueio:
        if ARQUIVO_ESTADO.exists():
            ARQUIVO_ESTADO.unlink()

    logger.info("Arquivo de estado removido.")
