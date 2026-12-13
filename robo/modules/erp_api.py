"""Módulo de integração REST com API do ERP usando fila e retry (Aulas 12 e 13)."""

from __future__ import annotations

import logging
from typing import Any

from config.settings import Settings


def executar_erp(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Lança faturas na API REST do ERP e gera robo/saida/lancamentos_erp.csv."""
    raise NotImplementedError("Etapa 'erp' ainda não implementada.")
