"""Módulo de extração e aprovação no Portal de Fornecedores via Selenium (Aulas 08 e 09)."""

from __future__ import annotations

import logging
from typing import Any

from config.settings import Settings


def executar_portal(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Extrai pendências e aprova faturas dentro do limite no portal."""
    raise NotImplementedError("Etapa 'portal' ainda não implementada.")
