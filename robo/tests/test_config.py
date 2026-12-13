"""Testes unitários para configuração tipada, mascaramento e CLI."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import format_config_report, load_settings
from main import main
from modules.logger import mask_email


def test_load_settings_converte_tipos_e_false(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Garante conversão correta de str, int, float e bool (incluindo 'false' -> False)."""
    for var in (
        "BOT_NAME",
        "MAX_RETRIES",
        "TIMEOUT_SEGUNDOS",
        "MODO_PRODUCAO",
        "LIMITE_ALCADA",
        "LIMITE_MARKETING",
        "PORTA_SMTP",
        "TSL",
        "PORTAL_SENHA",
        "TOKEN_API",
    ):
        monkeypatch.delenv(var, raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                'BOT_NAME="RoboTeste"',
                "MAX_RETRIES=3",
                "TIMEOUT_SEGUNDOS=12.5",
                "MODO_PRODUCAO=false",
                "LIMITE_ALCADA=15000.50",
                "LIMITE_MARKETING=4500.00",
                "PORTA_SMTP=1025",
                "TSL=false",
                "PORTAL_SENHA=segredo123",
                "TOKEN_API=tk-teste",
            ]
        ),
        encoding="utf-8",
    )

    settings = load_settings(env_path=env_file, override=True)

    assert settings.BOT_NAME == "RoboTeste"
    assert isinstance(settings.BOT_NAME, str)
    assert settings.MAX_RETRIES == 3
    assert isinstance(settings.MAX_RETRIES, int)
    assert settings.TIMEOUT_SEGUNDOS == 12.5
    assert isinstance(settings.TIMEOUT_SEGUNDOS, float)
    assert settings.MODO_PRODUCAO is False
    assert isinstance(settings.MODO_PRODUCAO, bool)
    assert settings.LIMITE_ALCADA == 15000.50
    assert settings.LIMITE_MARKETING == 4500.00
    assert settings.PORTA_SMTP == 1025
    assert settings.TSL is False


def test_load_settings_valor_booleano_invalido(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Valor booleano inválido deve gerar ValueError explícito."""
    monkeypatch.delenv("MODO_PRODUCAO", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("MODO_PRODUCAO=talvez\n", encoding="utf-8")

    with pytest.raises(ValueError, match="MODO_PRODUCAO"):
        load_settings(env_path=env_file, override=True)


def test_format_config_report_mascara_segredos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Senhas e tokens não devem aparecer em texto claro no relatório de config."""
    monkeypatch.delenv("PORTAL_SENHA", raising=False)
    monkeypatch.delenv("TOKEN_API", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("PORTAL_SENHA=minha-senha\nTOKEN_API=meu-token\n", encoding="utf-8")

    settings = load_settings(env_path=env_file, override=True)
    report = format_config_report(settings)

    assert "minha-senha" not in report
    assert "meu-token" not in report
    assert "PORTAL_SENHA = ****" in report
    assert "TOKEN_API = ****" in report
    assert "<class 'bool'>" in report


def test_mask_email_lgpd() -> None:
    """E-mails devem ser mascarados mantendo apenas prefixo curto e domínio."""
    assert mask_email("contato@fornecedor.com.br") == "co***@fornecedor.com.br"
    assert mask_email("a@x.com") == "a***@x.com"
    assert mask_email("invalido") == "***"


def test_cli_config_retorna_zero(capsys: pytest.CaptureFixture[str]) -> None:
    """Execução de main(['config']) deve retornar código 0 e mascarar segredos."""
    code = main(["config"])
    captured = capsys.readouterr()

    assert code == 0
    assert "=== Configurações carregadas ===" in captured.out
    assert "PORTAL_SENHA = ****" in captured.out
    assert "TOKEN_API = ****" in captured.out
