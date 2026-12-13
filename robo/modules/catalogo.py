"""Módulo de raspagem do catálogo de preços (Aula 10)."""

from __future__ import annotations

import logging
from typing import Any

from config.settings import Settings


def executar_catalogo(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Raspa o catálogo respeitando robots.txt e gera robo/saida/catalogo.csv."""
    raise NotImplementedError("Etapa 'catalogo' ainda não implementada.")
