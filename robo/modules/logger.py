import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path


def mascarar_email(email: str) -> str:
    if not email or "@" not in email:
        return email
    usuario, dominio = email.split("@", 1)
    if len(usuario) <= 2:
        prefixo = usuario[0] + "*"
    else:
        prefixo = usuario[:2] + "***"
    return f"{prefixo}@{dominio}"


def mascarar_texto_lgpd(texto: str) -> str:
    return re.sub(
        r"([a-zA-Z0-9_.+-]{1,2})[a-zA-Z0-9_.+-]*(@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)",
        r"\1***\2",
        texto,
    )


def configurar_logger(dir_saida: Path) -> logging.Logger:
    logger = logging.getLogger("ContaFacilRPA")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    dir_logs = dir_saida / "logs"
    dir_logs.mkdir(parents=True, exist_ok=True)
    arquivo_log = dir_logs / "robo.log"

    formato = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(threadName)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        arquivo_log, maxBytes=1_048_576, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formato)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formato)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger
