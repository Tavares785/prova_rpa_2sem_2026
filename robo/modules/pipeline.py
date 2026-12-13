"""Orquestrador do fluxo completo 'tudo' (lote, catalogo, faturas, erp, portal, email)."""

from __future__ import annotations

import logging
from typing import Any, Callable

from config.settings import Settings
from modules.catalogo import executar_catalogo
from modules.email_sender import executar_email
from modules.erp_api import executar_erp
from modules.estado import clear_state
from modules.faturas import executar_faturas
from modules.lote import executar_lote
from modules.portal import executar_portal

PipelineStep = tuple[str, Callable[[Settings, logging.Logger], dict[str, Any]]]

PIPELINE_STEPS: tuple[PipelineStep, ...] = (
    ("lote", executar_lote),
    ("catalogo", executar_catalogo),
    ("faturas", executar_faturas),
    ("erp", executar_erp),
    ("portal", executar_portal),
    ("email", executar_email),
)


def executar_tudo(
    settings: Settings,
    logger: logging.Logger,
    *,
    limpar_estado: bool = False,
) -> dict[str, Any]:
    """Executa todas as etapas não-desktop na ordem definida pela especificação."""
    if limpar_estado:
        if clear_state(settings.ESTADO_DIR):
            logger.info("Estado anterior removido (--limpar-estado).")

    resultados: dict[str, Any] = {}
    for step_name, step_fn in PIPELINE_STEPS:
        logger.info("Iniciando etapa '%s'.", step_name)
        resultados[step_name] = step_fn(settings, logger)
        logger.info("Etapa '%s' concluída.", step_name)
    return resultados
