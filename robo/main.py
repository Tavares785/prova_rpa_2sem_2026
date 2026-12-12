import logging
import sys
from pathlib import Path

from config.settings import Config, exibir_config
from modules.catalogo import executar_catalogo
from modules.desktop import executar_desktop
from modules.email_sender import executar_email
from modules.erp import executar_erp
from modules.faturas import executar_faturas
from modules.logger import configurar_logger
from modules.lote import executar_lotes
from modules.portal import executar_portal


def _limpar_estado(estado_file: Path, logger: logging.Logger) -> None:
    if estado_file.exists():
        estado_file.unlink()
        logger.info("Arquivo de estado removido: %s", estado_file)


def executar_tudo(cfg: Config, logger: logging.Logger) -> None:
    # Ordem obrigatória da seção 3: lote, catalogo, faturas, erp, portal, email
    executar_lotes(cfg, logger)
    executar_catalogo(cfg, logger)
    executar_faturas(cfg, logger)
    executar_erp(cfg, logger)
    executar_portal(cfg, logger)
    executar_email(cfg, logger)


def _despachar_comando(comando: str, flags: set[str], cfg: Config, logger: logging.Logger) -> int:
    flags_invalidas = flags - {"--limpar-estado"}
    if flags_invalidas:
        logger.error("Flag(s) inválida(s): %s", ", ".join(sorted(flags_invalidas)))
        return 1

    if "--limpar-estado" in flags and comando != "tudo":
        logger.error("A flag --limpar-estado é permitida apenas no comando 'tudo'.")
        return 1

    try:
        if comando == "config":
            exibir_config(cfg)
        elif comando == "lote":
            executar_lotes(cfg, logger)
        elif comando == "desktop":
            executar_desktop(cfg, logger)
        elif comando == "catalogo":
            executar_catalogo(cfg, logger)
        elif comando == "faturas":
            executar_faturas(cfg, logger)
        elif comando == "erp":
            executar_erp(cfg, logger)
        elif comando == "portal":
            executar_portal(cfg, logger)
        elif comando == "email":
            executar_email(cfg, logger)
        elif comando == "tudo":
            if "--limpar-estado" in flags:
                _limpar_estado(cfg.estado_file, logger)
            executar_tudo(cfg, logger)
        else:
            logger.error("Comando desconhecido: %s", comando)
            return 1
        return 0
    except Exception as exc:
        logger.exception("Falha na execução do comando '%s': %s", comando, exc)
        return 1


def _menu_interativo(cfg: Config, logger: logging.Logger) -> int:
    opcoes: dict[str, str] = {
        "1": "config",
        "2": "lote",
        "3": "desktop",
        "4": "catalogo",
        "5": "faturas",
        "6": "erp",
        "7": "portal",
        "8": "email",
        "9": "tudo",
    }

    while True:
        print("\n=== Robô Contas a Pagar - ContaFacil BPO ===")
        print("1 - config")
        print("2 - lote")
        print("3 - desktop")
        print("4 - catalogo")
        print("5 - faturas")
        print("6 - erp")
        print("7 - portal")
        print("8 - email")
        print("9 - tudo")
        print("0 - Sair")

        try:
            escolha = input("Escolha uma opção: ").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            logger.info("Execução encerrada pelo usuário.")
            return 0

        if escolha == "0":
            logger.info("Saindo do menu interativo.")
            return 0

        comando = opcoes.get(escolha)
        if not comando:
            print("Opção inválida.")
            continue

        _despachar_comando(comando, set(), cfg, logger)


def main(args: list[str] | None = None) -> int:
    argv = sys.argv[1:] if args is None else args
    cfg = Config()
    logger = configurar_logger(cfg.saida_dir / "logs")

    try:
        if not argv:
            return _menu_interativo(cfg, logger)

        comando = argv[0].strip().lower()
        flags = {arg.strip() for arg in argv[1:]}
        return _despachar_comando(comando, flags, cfg, logger)
    except (KeyboardInterrupt, EOFError):
        print()
        logger.info("Processo interrompido pelo usuário.")
        return 0


if __name__ == "__main__":
    sys.exit(main())