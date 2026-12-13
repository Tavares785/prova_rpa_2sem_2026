"""Módulo de lançamentos no ERP desktop via PyAutoGUI (Aulas 06 e 07)."""

from __future__ import annotations

import logging
from typing import Any

from config.settings import Settings


def executar_desktop(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Lança pagamentos aprovados no ERP Legado Desktop."""
    raise NotImplementedError("Etapa 'desktop' ainda não implementada.")
