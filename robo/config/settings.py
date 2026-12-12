import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BASE_DIR.parent
load_dotenv(BASE_DIR / ".env")


def _to_bool(valor: str | None, padrao: bool = False) -> bool:
    if valor is None:
        return padrao
    return valor.strip().lower() in {"1", "true", "sim", "yes", "on"}


@dataclass(frozen=True)
class Config:
    bot_name: str = os.getenv("BOT_NAME", "ContaFacilBot")
    ra_aluno: str = os.getenv("RA_ALUNO", "000000")
    max_retries: int = int(os.getenv("MAX_RETRIES", "3"))
    timeout_segundos: float = float(os.getenv("TIMEOUT_SEGUNDOS", "10.0"))
    modo_producao: bool = _to_bool(os.getenv("MODO_PRODUCAO"), False)
    limite_alcada: float = float(os.getenv("LIMITE_ALCADA", "10000.00"))
    limite_marketing: float = float(os.getenv("LIMITE_MARKETING", "5000.00"))

    portal_url: str = os.getenv("PORTAL_URL", "http://localhost:8000/portal/login.html")
    portal_user: str = os.getenv("PORTAL_USER", "")
    portal_pass: str = os.getenv("PORTAL_PASS", "")

    catalogo_url: str = os.getenv("CATALOGO_URL", "http://localhost:8000/catalogo/")
    api_cotacao_url: str = os.getenv("API_COTACAO_URL", "http://localhost:8000/api/cotacao")
    api_erp_url: str = os.getenv("API_ERP_URL", "http://localhost:8000/api/erp/lancamentos")
    api_erp_token: str = os.getenv("API_ERP_TOKEN", "")

    smtp_host: str = os.getenv("SMTP_HOST", "localhost")
    smtp_port: int = int(os.getenv("SMTP_PORT", "1025"))
    smtp_tls: bool = _to_bool(os.getenv("SMTP_TLS"), False)
    smtp_user: str = os.getenv("SMTP_USER", "")
    smtp_pass: str = os.getenv("SMTP_PASS", "")
    email_remetente: str = os.getenv("EMAIL_REMETENTE", "robo@contafacil.com.br")
    email_destinatario: str = os.getenv("EMAIL_DESTINATARIO", "gestor@contafacil.com.br")

    dados_dir: Path = ROOT_DIR / "dados"
    saida_dir: Path = BASE_DIR / "saida"
    estado_file: Path = BASE_DIR / "estado" / "estado.json"


SEGREDOS = {"portal_pass", "api_erp_token", "smtp_pass"}


def exibir_config(cfg: Config) -> None:
    for campo, valor in cfg.__dict__.items():
        exibido = "****" if campo in SEGREDOS else valor
        print(f"{campo}: {exibido} ({type(valor).__name__})")