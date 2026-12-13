"""Carregamento e tipagem de configurações a partir de variáveis de ambiente / .env."""

from __future__ import annotations

import os
from dataclasses import dataclass, fields
from pathlib import Path

from dotenv import load_dotenv

ROBO_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = ROBO_DIR.parent

SECRET_FIELDS = frozenset({"PORTAL_SENHA", "TOKEN_API", "SMTP_SENHA"})


def _parse_bool(raw: str | None, default: bool, name: str) -> bool:
    """Converte string de ambiente para booleano de forma explícita."""
    if raw is None or raw.strip() == "":
        return default
    normalized = raw.strip().lower()
    if normalized in {"true", "1", "yes", "sim", "on"}:
        return True
    if normalized in {"false", "0", "no", "nao", "não", "off"}:
        return False
    raise ValueError(f"Valor booleano inválido para {name}: {raw!r}")


def _parse_int(raw: str | None, default: int, name: str) -> int:
    """Converte string de ambiente para inteiro."""
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Valor inteiro inválido para {name}: {raw!r}") from exc


def _parse_float(raw: str | None, default: float, name: str) -> float:
    """Converte string de ambiente para float."""
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw.strip().replace(",", "."))
    except ValueError as exc:
        raise ValueError(f"Valor float inválido para {name}: {raw!r}") from exc


def _get_env(*names: str, default: str = "") -> str:
    """Retorna a primeira variável de ambiente não vazia entre os nomes informados."""
    for name in names:
        value = os.getenv(name)
        if value is not None and value.strip() != "":
            return value.strip()
    return default


@dataclass(frozen=True)
class Settings:
    """Configurações tipadas da solução ContaFacil BPO."""

    BOT_NAME: str
    MAX_RETRIES: int
    TIMEOUT_SEGUNDOS: float
    MODO_PRODUCAO: bool
    LIMITE_ALCADA: float
    LIMITE_MARKETING: float
    CONTAS_ROBO: str
    PORTAL_SENHA: str
    cota: str
    lacamento: str
    TOKEN_API: str
    HOST: str
    PORTA_SMTP: int
    LOGIN: str
    URL_CATAL: str
    RA: str
    EMAIL_REMETENTE: str
    EMAIL_DESTINATARIO: str
    TSL: bool
    SMTP_USUARIO: str
    SMTP_SENHA: str
    DADOS_DIR: Path
    SAIDA_DIR: Path
    LOGS_DIR: Path
    EVIDENCIAS_DIR: Path
    ESTADO_DIR: Path


def load_settings(env_path: Path | None = None, *, override: bool = False) -> Settings:
    """Carrega variáveis do .env e ambiente, convertendo para os tipos esperados."""
    target_env = env_path if env_path is not None else (ROBO_DIR / ".env")
    if target_env.exists():
        load_dotenv(dotenv_path=target_env, override=override)

    dados_dir = Path(_get_env("DADOS_DIR", default=str(ROOT_DIR / "dados")))
    saida_dir = Path(_get_env("SAIDA_DIR", default=str(ROBO_DIR / "saida")))
    logs_dir = Path(_get_env("LOGS_DIR", default=str(saida_dir / "logs")))
    evidencias_dir = Path(_get_env("EVIDENCIAS_DIR", default=str(saida_dir / "evidencias")))
    estado_dir = Path(_get_env("ESTADO_DIR", default=str(ROBO_DIR / "estado")))

    return Settings(
        BOT_NAME=_get_env("BOT_NAME", default="ContaFacilBot"),
        MAX_RETRIES=_parse_int(_get_env("MAX_RETRIES"), 5, "MAX_RETRIES"),
        TIMEOUT_SEGUNDOS=_parse_float(_get_env("TIMEOUT_SEGUNDOS"), 10.0, "TIMEOUT_SEGUNDOS"),
        MODO_PRODUCAO=_parse_bool(_get_env("MODO_PRODUCAO"), False, "MODO_PRODUCAO"),
        LIMITE_ALCADA=_parse_float(_get_env("LIMITE_ALCADA"), 10000.00, "LIMITE_ALCADA"),
        LIMITE_MARKETING=_parse_float(_get_env("LIMITE_MARKETING"), 5000.00, "LIMITE_MARKETING"),
        CONTAS_ROBO=_get_env("CONTAS_ROBO", "PORTAL_USUARIO", default="robo.contas"),
        PORTAL_SENHA=_get_env("PORTAL_SENHA", default=""),
        cota=_get_env("cota", "URL_COTACAO", default="http://localhost:8000/api/cotacao/"),
        lacamento=_get_env("lacamento", "URL_ERP_API", default="http://localhost:8000/api/erp/lancamentos"),
        TOKEN_API=_get_env("TOKEN_API", default=""),
        HOST=_get_env("HOST", "SMTP_HOST", default="localhost"),
        PORTA_SMTP=_parse_int(_get_env("PORTA_SMTP", "SMTP_PORT"), 1025, "PORTA_SMTP"),
        LOGIN=_get_env("LOGIN", "URL_PORTAL", default="http://localhost:8000/portal/login.html"),
        URL_CATAL=_get_env("URL_CATAL", "URL_CATALOGO", default="http://localhost:8000/catalogo/"),
        RA=_get_env("RA", default="0000000"),
        EMAIL_REMETENTE=_get_env("EMAIL_REMETENTE", default="robo@contafacil.local"),
        EMAIL_DESTINATARIO=_get_env("EMAIL_DESTINATARIO", default="gestor@contafacil.local"),
        TSL=_parse_bool(_get_env("TSL", "SMTP_TLS"), False, "TSL"),
        SMTP_USUARIO=_get_env("SMTP_USUARIO", default="robo@contafacil.local"),
        SMTP_SENHA=_get_env("SMTP_SENHA", default=""),
        DADOS_DIR=dados_dir,
        SAIDA_DIR=saida_dir,
        LOGS_DIR=logs_dir,
        EVIDENCIAS_DIR=evidencias_dir,
        ESTADO_DIR=estado_dir,
    )


def format_config_report(settings: Settings) -> str:
    """Formata as configurações carregadas com tipos e segredos mascarados."""
    lines = ["=== Configurações carregadas ==="]
    for field in fields(settings):
        value = getattr(settings, field.name)
        display_value = "****" if field.name in SECRET_FIELDS else repr(value)
        lines.append(f"{field.name} = {display_value} | {type(value)}")
    return "\n".join(lines)
