"""Módulo de envio do resumo por e-mail via SMTP (Aula 12)."""

from __future__ import annotations

import logging
from typing import Any

from config.settings import Settings


def executar_email(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Envia e-mail com resumo da execução e relatorio_faturas.xlsx em anexo."""
    raise NotImplementedError("Etapa 'email' ainda não implementada.")
