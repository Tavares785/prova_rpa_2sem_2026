"""Testes unitários do módulo email_sender (Aula 12), sem servidor SMTP real."""

from __future__ import annotations

import logging
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import openpyxl
import pytest

from config.settings import load_settings
from modules.email_sender import (
    ASSUNTO_PREFIXO,
    coletar_resumo_execucao,
    enviar_email_resumo,
    montar_mensagem_email,
)


def _criar_saidas_exemplo(saida_dir: Path) -> Path:
    saida_dir.mkdir(parents=True, exist_ok=True)
    (saida_dir / "lote_resultado.csv").write_text(
        "\n".join(
            [
                "lote,id_pagamento,cnpj,valor,vencimento,status",
                "lote_01,PG-0101,11.222.333/0001-81,1250.00,05/12/2026,APROVADO",
                "lote_01,PG-0103,33.444.555/0001-81,12500.00,07/12/2026,AUDITORIA",
            ]
        ),
        encoding="utf-8",
    )
    (saida_dir / "lancamentos_erp.csv").write_text(
        "\n".join(
            [
                "numero,status,id_erp,tentativas",
                "NF-2026-0101,LANCADO,ERP-123,1",
                "NF-2026-0102,JA_LANCADO,ERP-456,0",
            ]
        ),
        encoding="utf-8",
    )
    (saida_dir / "portal_aprovacoes.csv").write_text(
        "\n".join(
            [
                "numero,centro_custo,status,protocolo",
                "FT-5001,CC-100,APROVADA,PRT-111",
                "FT-5003,,AGUARDANDO_HUMANO,",
            ]
        ),
        encoding="utf-8",
    )
    (saida_dir / "catalogo.csv").write_text(
        "\n".join(
            [
                "sku,nome,fornecedor,preco,em_promocao",
                "SKU-1001,Item A,Forn A,10.00,sim",
                "SKU-1002,Item B,Forn B,20.00,nao",
            ]
        ),
        encoding="utf-8",
    )

    xlsx_path = saida_dir / "relatorio_faturas.xlsx"
    wb = openpyxl.Workbook()
    ws_f = wb.active
    ws_f.title = "faturas"
    ws_f.append(["arquivo", "numero"])
    ws_f.append(["nf1.pdf", "NF-2026-0101"])
    ws_f.append(["nf2.pdf", "NF-2026-0102"])

    ws_p = wb.create_sheet("pendencias")
    ws_p.append(["arquivo", "motivo"])
    ws_p.append(["corr.pdf", "ARQUIVO_ILEGIVEL"])

    ws_a = wb.create_sheet("anomalias")
    ws_a.append(["arquivo", "tipo", "detalhe"])
    ws_a.append(["nf1.pdf", "VALOR_ACIMA_ALCADA", "detalhe"])

    wb.save(xlsx_path)
    wb.close()
    return xlsx_path


class _FakeSMTP:
    def __init__(self, host: str, port: int, timeout: float = 10.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.starttls_called = False
        self.login_args: tuple[str, str] | None = None
        self.sent_messages: list[EmailMessage] = []

    def __enter__(self) -> _FakeSMTP:
        return self

    def __exit__(self, *args: Any) -> None:
        pass

    def starttls(self) -> None:
        self.starttls_called = True

    def login(self, user: str, password: str) -> None:
        self.login_args = (user, password)

    def send_message(self, msg: EmailMessage) -> None:
        self.sent_messages.append(msg)


def _make_settings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    tls: str = "false",
    smtp_pass: str = "",
) -> Any:
    monkeypatch.setenv("SAIDA_DIR", str(tmp_path / "saida"))
    monkeypatch.setenv("HOST", "localhost")
    monkeypatch.setenv("PORTA_SMTP", "1025")
    monkeypatch.setenv("TSL", tls)
    monkeypatch.setenv("SMTP_USUARIO", "robo@teste.local")
    monkeypatch.setenv("SMTP_SENHA", smtp_pass)
    monkeypatch.setenv("EMAIL_REMETENTE", "robo@teste.local")
    monkeypatch.setenv("EMAIL_DESTINATARIO", "gestor@teste.local")
    return load_settings(env_path=tmp_path / ".env_none", override=True)


def test_coletar_resumo_e_montar_mensagem_com_anexo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(tmp_path, monkeypatch)
    anexo = _criar_saidas_exemplo(settings.SAIDA_DIR)

    resumo = coletar_resumo_execucao(settings.SAIDA_DIR, logging.getLogger("test_email_resumo"))
    assert resumo["pagamentos_por_status"] == {"APROVADO": 1, "AUDITORIA": 1}
    assert resumo["faturas_validas"] == 2
    assert resumo["faturas_pendencias"] == 1
    assert resumo["faturas_anomalias"] == 1
    assert resumo["erp_por_status"] == {"JA_LANCADO": 1, "LANCADO": 1}
    assert resumo["portal_por_status"] == {"AGUARDANDO_HUMANO": 1, "APROVADA": 1}
    assert resumo["total_catalogo"] == 2
    assert resumo["catalogo_promocao"] == 1

    msg = montar_mensagem_email(settings, resumo, anexo)
    assert msg["Subject"].startswith(ASSUNTO_PREFIXO)
    assert msg["From"] == "robo@teste.local"
    assert msg["To"] == "gestor@teste.local"

    corpo = msg.get_body(preferencelist=("plain",)).get_content()
    assert "APROVADO: 1" in corpo
    assert "faturas válidas processadas: 2" in corpo
    assert "produtos coletados: 2" in corpo

    anexos = list(msg.iter_attachments())
    assert len(anexos) == 1
    assert anexos[0].get_filename() == "relatorio_faturas.xlsx"


def test_enviar_email_sem_tls_e_sem_login(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(tmp_path, monkeypatch, tls="false", smtp_pass="")
    _criar_saidas_exemplo(settings.SAIDA_DIR)

    instancias: list[_FakeSMTP] = []

    def factory(host: str, port: int, timeout: float = 10.0) -> _FakeSMTP:
        cli = _FakeSMTP(host, port, timeout)
        instancias.append(cli)
        return cli

    enviar_email_resumo(settings, logging.getLogger("test_email_no_tls"), smtp_factory=factory)

    assert len(instancias) == 1
    assert instancias[0].starttls_called is False
    assert instancias[0].login_args is None
    assert len(instancias[0].sent_messages) == 1


def test_enviar_email_com_tls_e_login(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(tmp_path, monkeypatch, tls="true", smtp_pass="app-pass")
    _criar_saidas_exemplo(settings.SAIDA_DIR)

    instancias: list[_FakeSMTP] = []

    def factory(host: str, port: int, timeout: float = 10.0) -> _FakeSMTP:
        cli = _FakeSMTP(host, port, timeout)
        instancias.append(cli)
        return cli

    enviar_email_resumo(settings, logging.getLogger("test_email_tls"), smtp_factory=factory)

    assert instancias[0].starttls_called is True
    assert instancias[0].login_args == ("robo@teste.local", "app-pass")
    assert len(instancias[0].sent_messages) == 1


def test_montar_mensagem_sem_anexo_falha(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(tmp_path, monkeypatch)
    with pytest.raises(FileNotFoundError):
        montar_mensagem_email(
            settings,
            {
                "total_pagamentos": 0,
                "pagamentos_por_status": {},
                "faturas_validas": 0,
                "faturas_pendencias": 0,
                "faturas_anomalias": 0,
                "total_erp": 0,
                "erp_por_status": {},
                "total_portal": 0,
                "portal_por_status": {},
                "total_catalogo": 0,
                "catalogo_promocao": 0,
            },
            tmp_path / "nao_existe.xlsx",
        )
