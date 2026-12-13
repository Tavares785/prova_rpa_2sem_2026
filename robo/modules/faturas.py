"""Módulo de extração de faturas PDF, cotações assíncronas e relatório Excel (Aulas 11 e 13)."""

from __future__ import annotations

import logging
from typing import Any

from config.settings import Settings


def executar_faturas(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Extrai dados dos PDFs, converte moedas e gera robo/saida/relatorio_faturas.xlsx."""
    raise NotImplementedError("Etapa 'faturas' ainda não implementada.")
