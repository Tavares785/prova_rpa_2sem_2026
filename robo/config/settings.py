import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
RAIZ_REPO = BASE_DIR.parent

load_dotenv(BASE_DIR / ".env")


def _para_bool(valor: str | None, padrao: bool = False) -> bool:
    if valor is None:
        return padrao
    return valor.strip().lower() in ("1", "true", "sim", "yes", "on")


@dataclass
class Settings:
    BOT_NAME: str
    RA_ALUNO: str
    MODO_PRODUCAO: bool
    MAX_RETRIES: int
    TIMEOUT_SEGUNDOS: float

    LIMITE_ALCADA: float
    LIMITE_MARKETING: float

    PORTAL_URL: str
    PORTAL_USUARIO: str
    PORTAL_SENHA: str

    CATALOGO_URL: str
    API_COTACAO_URL: str
    API_ERP_URL: str
    API_ERP_TOKEN: str

    JANELA_ERP_TITULO: str

    SMTP_HOST: str
    SMTP_PORT: int
    SMTP_USAR_TLS: bool
    SMTP_USUARIO: str
    SMTP_SENHA: str
    EMAIL_REMETENTE: str
    EMAIL_DESTINATARIO: str

    DIR_DADOS: Path = RAIZ_REPO / "dados"
    DIR_SAIDA: Path = BASE_DIR / "saida"
    DIR_ESTADO: Path = BASE_DIR / "estado"


def carregar_config() -> Settings:
    return Settings(
        BOT_NAME=os.getenv("BOT_NAME", "ContaFacilBot"),
        RA_ALUNO=os.getenv("RA_ALUNO", "6326020"),
        MODO_PRODUCAO=_para_bool(os.getenv("MODO_PRODUCAO"), False),
        MAX_RETRIES=int(os.getenv("MAX_RETRIES", "3")),
        TIMEOUT_SEGUNDOS=float(os.getenv("TIMEOUT_SEGUNDOS", "10.0")),
        LIMITE_ALCADA=float(os.getenv("LIMITE_ALCADA", "10000.00")),
        LIMITE_MARKETING=float(os.getenv("LIMITE_MARKETING", "5000.00")),
        PORTAL_URL=os.getenv("PORTAL_URL", "http://localhost:8000/portal/login.html"),
        PORTAL_USUARIO=os.getenv("PORTAL_USUARIO", ""),
        PORTAL_SENHA=os.getenv("PORTAL_SENHA", ""),
        CATALOGO_URL=os.getenv("CATALOGO_URL", "http://localhost:8000/catalogo/"),
        API_COTACAO_URL=os.getenv("API_COTACAO_URL", "http://localhost:8000/api/cotacao"),
        API_ERP_URL=os.getenv("API_ERP_URL", "http://localhost:8000/api/erp/lancamentos"),
        API_ERP_TOKEN=os.getenv("API_ERP_TOKEN", ""),
        JANELA_ERP_TITULO=os.getenv("JANELA_ERP_TITULO", "ERP Legado - Contas a Pagar"),
        SMTP_HOST=os.getenv("SMTP_HOST", "localhost"),
        SMTP_PORT=int(os.getenv("SMTP_PORT", "1025")),
        SMTP_USAR_TLS=_para_bool(os.getenv("SMTP_USAR_TLS"), False),
        SMTP_USUARIO=os.getenv("SMTP_USUARIO", ""),
        SMTP_SENHA=os.getenv("SMTP_SENHA", ""),
        EMAIL_REMETENTE=os.getenv("EMAIL_REMETENTE", "robo@contafacil.com.br"),
        EMAIL_DESTINATARIO=os.getenv("EMAIL_DESTINATARIO", "gestor@contafacil.com.br"),
    )


def exibir_config(cfg: Settings) -> None:
    campos_secretos = {"PORTAL_SENHA", "API_ERP_TOKEN", "SMTP_SENHA"}
    print("=== CONFIGURACAO DO ROBO ===")
    for campo, valor in cfg.__dict__.items():
        tipo = type(valor).__name__
        if campo in campos_secretos:
            exibido = "****" if valor else "(vazio)"
        else:
            exibido = valor
        print(f"{campo}: {exibido} ({tipo})")
