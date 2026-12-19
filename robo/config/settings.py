import os
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parents[2]

ENV_FILE = BASE_DIR / "robo" / ".env"
load_dotenv(ENV_FILE)


def obter_bool(nome: str, padrao: bool = False) -> bool:
    valor = os.getenv(nome)

    if valor is None:
        return padrao

    return valor.strip().lower() in (
        "true",
        "1",
        "yes",
        "sim",
    )


BOT_NAME: str = os.getenv(
    "BOT_NAME",
    "ContaFacilBot",
)

MAX_RETRIES: int = int(
    os.getenv("MAX_RETRIES", "3")
)

TIMEOUT_SEGUNDOS: float = float(
    os.getenv("TIMEOUT_SEGUNDOS", "10.0")
)

MODO_PRODUCAO: bool = obter_bool(
    "MODO_PRODUCAO",
    False,
)

LIMITE_ALCADA: float = float(
    os.getenv("LIMITE_ALCADA", "10000.00")
)

LIMITE_MARKETING: float = float(
    os.getenv("LIMITE_MARKETING", "5000.00")
)

RA: str = os.getenv("RA", "")

PORTAL_URL: str = os.getenv(
    "PORTAL_URL",
    "http://localhost:8000",
)

PORTAL_USUARIO: str = os.getenv(
    "PORTAL_USUARIO",
    "",
)

PORTAL_SENHA: str = os.getenv(
    "PORTAL_SENHA",
    "",
)

ERP_API_URL: str = os.getenv(
    "ERP_API_URL",
    "http://localhost:8000/api/erp/lancamentos",
)

ERP_TOKEN: str = os.getenv(
    "ERP_TOKEN",
    "",
)

SMTP_HOST: str = os.getenv(
    "SMTP_HOST",
    "localhost",
)

SMTP_PORT: int = int(
    os.getenv("SMTP_PORT", "1025")
)

SMTP_USUARIO: str = os.getenv(
    "SMTP_USUARIO",
    "",
)

SMTP_SENHA: str = os.getenv(
    "SMTP_SENHA",
    "",
)

SMTP_REMETENTE: str = os.getenv(
    "SMTP_REMETENTE",
    "",
)

SMTP_DESTINATARIO: str = os.getenv(
    "SMTP_DESTINATARIO",
    "",
)


DADOS_DIR = BASE_DIR / "dados"

FATURAS_DIR = DADOS_DIR / "faturas"

FORNECEDORES_FILE = DADOS_DIR / "fornecedores.xlsx"

SAIDA_DIR = BASE_DIR / "robo" / "saida"
