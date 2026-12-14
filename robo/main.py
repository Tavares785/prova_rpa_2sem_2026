"""Ponto de entrada CLI e menu interativo do robô ContaFacil BPO."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from typing import Callable

from config.settings import Settings, format_config_report, load_settings
from modules.catalogo import executar_catalogo
from modules.desktop import executar_desktop
from modules.email_sender import executar_email
from modules.erp_api import executar_erp
from modules.estado import clear_state
from modules.faturas import executar_faturas
from modules.logger import setup_logger
from modules.lote import executar_lote
from modules.pipeline import executar_tudo
from modules.portal import executar_portal

CommandHandler = Callable[[Settings, logging.Logger, bool], int]


def _run_config(settings: Settings, logger: logging.Logger, _limpar_estado: bool) -> int:
    report = format_config_report(settings)
    print(report)
    logger.info("Comando 'config' executado com sucesso.")
    return 0


def _wrap_module(
    name: str,
    fn: Callable[[Settings, logging.Logger], object],
) -> CommandHandler:
    def _handler(settings: Settings, logger: logging.Logger, _limpar_estado: bool) -> int:
        logger.info("Executando comando '%s'.", name)
        fn(settings, logger)
        logger.info("Comando '%s' finalizado com sucesso.", name)
        return 0

    return _handler


def _run_tudo(settings: Settings, logger: logging.Logger, limpar_estado: bool) -> int:
    logger.info("Executando comando 'tudo' (limpar_estado=%s).", limpar_estado)
    executar_tudo(settings, logger, limpar_estado=limpar_estado)
    logger.info("Comando 'tudo' finalizado com sucesso.")
    return 0


COMMANDS: dict[str, tuple[str, CommandHandler]] = {
    "config": ("Mostra a configuração carregada, com tipos e segredos mascarados", _run_config),
    "lote": ("Processa os lotes de pagamento", _wrap_module("lote", executar_lote)),
    "desktop": ("Lança no ERP desktop os pagamentos aprovados", _wrap_module("desktop", executar_desktop)),
    "catalogo": ("Raspa o catálogo de preços", _wrap_module("catalogo", executar_catalogo)),
    "faturas": ("Lê os PDFs e gera o relatório Excel", _wrap_module("faturas", executar_faturas)),
    "erp": ("Lança as faturas na API do ERP", _wrap_module("erp", executar_erp)),
    "portal": ("Extrai as pendências do portal e aprova as faturas", _wrap_module("portal", executar_portal)),
    "email": ("Envia o resumo da execução por e-mail", _wrap_module("email", executar_email)),
    "tudo": ("Executa lote, catalogo, faturas, erp, portal e email nesta ordem", _run_tudo),
}

MENU_ORDER: tuple[str, ...] = (
    "config",
    "lote",
    "desktop",
    "catalogo",
    "faturas",
    "erp",
    "portal",
    "email",
    "tudo",
)


def execute_command(
    command: str,
    settings: Settings,
    logger: logging.Logger,
    *,
    limpar_estado: bool = False,
) -> int:
    """Executa um comando registrado garantindo tratamento global de exceções."""
    entry = COMMANDS.get(command)
    if entry is None:
        print(f"Comando desconhecido: {command}", file=sys.stderr)
        return 2
    _, handler = entry
    try:
        if limpar_estado and command != "tudo":
            clear_state(settings.ESTADO_DIR)
        return handler(settings, logger, limpar_estado)
    except NotImplementedError as exc:
        logger.warning("Comando '%s' pendente de implementação: %s", command, exc)
        print(f"Aviso: {exc}", file=sys.stderr)
        return 1
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        logger.error("Erro operacional ao executar '%s': %s", command, exc)
        print(f"Erro ao executar '{command}': {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        logger.exception("Falha ao executar comando '%s': %s", command, exc)
        print(f"Erro ao executar '{command}': {exc}", file=sys.stderr)
        return 1


def run_interactive_menu(settings: Settings, logger: logging.Logger) -> int:
    """Exibe menu interativo em laço while True até o usuário selecionar 0 - Sair."""
    while True:
        print("\n=== Robô Contas a Pagar - ContaFacil BPO ===")
        for idx, cmd in enumerate(MENU_ORDER, start=1):
            desc, _ = COMMANDS[cmd]
            print(f"  {idx} - {cmd:<9} ({desc})")
        print("  0 - Sair")

        try:
            choice = input("Escolha uma opção: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nEncerrando menu interativo.")
            return 0

        if choice == "0":
            print("Saindo...")
            return 0

        if choice.isdigit() and 1 <= int(choice) <= len(MENU_ORDER):
            selected_cmd = MENU_ORDER[int(choice) - 1]
            execute_command(selected_cmd, settings, logger)
        elif choice in COMMANDS:
            execute_command(choice, settings, logger)
        else:
            print("Opção inválida. Tente novamente.")


def build_parser() -> argparse.ArgumentParser:
    """Cria o parser de argumentos de linha de comando."""
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Robô de Contas a Pagar - ContaFacil BPO",
    )
    parser.add_argument(
        "comando",
        nargs="?",
        choices=list(COMMANDS.keys()),
        help="Comando a executar em modo não supervisionado. Sem argumento, abre o menu interativo.",
    )
    parser.add_argument(
        "--limpar-estado",
        action="store_true",
        help="Remove robo/estado/estado.json antes de executar o comando.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Função principal da CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        settings = load_settings()
    except Exception as exc:  # noqa: BLE001
        print(f"Erro ao carregar configurações: {exc}", file=sys.stderr)
        return 1

    logger = setup_logger(settings.LOGS_DIR)

    if args.comando is None:
        return run_interactive_menu(settings, logger)

    return execute_command(
        args.comando,
        settings,
        logger,
        limpar_estado=args.limpar_estado,
    )


if __name__ == "__main__":
    sys.exit(main())
