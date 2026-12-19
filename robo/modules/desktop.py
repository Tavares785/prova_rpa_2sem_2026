
import csv
import json
import logging
import re
import subprocess
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation

from robo.config import settings
from robo.estado.controle import (
    registrar_item,
    item_concluido,
    consultar_item,
)


logger = logging.getLogger(__name__)

BASE_DIR = settings.BASE_DIR

ARQUIVO_RESULTADO = settings.SAIDA_DIR / "lote_resultado.csv"
ARQUIVO_ERP = BASE_DIR / "sistema" / "registros" / "erp_desktop.csv"

AUXILIAR_WINDOWS = BASE_DIR / "robo" / "modules" / "desktop_windows.py"

PYTHON_WINDOWS = (
    r"C:\Users\anacl\AppData\Local\Programs\Python"
    r"\Python314\python.exe"
)

TEMPO_ESPERA = 8


def caminho_windows(caminho) -> str:
    resultado = subprocess.run(
        ["wslpath", "-w", str(caminho)],
        capture_output=True,
        text=True,
        check=True,
    )
    return resultado.stdout.strip()

def executar_auxiliar(
    operacao: str,
    dados: dict | None = None,
) -> dict:
    """
    Executa o auxiliar usando o Python do Windows.
    Os dados são enviados em Base64 para evitar problemas
    de comunicação entre WSL, PowerShell e Python.
    """
    import base64

    auxiliar_windows = caminho_windows(AUXILIAR_WINDOWS)

    comando = (
        f"& '{PYTHON_WINDOWS}' "
        f"'{auxiliar_windows}' "
        f"'{operacao}'"
    )

    if dados is not None:
        conteudo = json.dumps(
            dados,
            ensure_ascii=False,
        ).encode("utf-8")

        dados_base64 = base64.b64encode(
            conteudo
        ).decode("ascii")

        comando += f" '{dados_base64}'"

    resultado = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            comando,
        ],
        capture_output=True,
        text=True,
        timeout=40,
    )

    resposta = None

    for linha in reversed(resultado.stdout.strip().splitlines()):
        try:
            resposta = json.loads(linha)
            break
        except json.JSONDecodeError:
            continue

    if resposta is None:
        raise RuntimeError(
            "O auxiliar do Windows não retornou uma resposta válida. "
            f"Saída: {resultado.stdout}. Erro: {resultado.stderr}"
        )

    if resultado.returncode != 0 or resposta.get("sucesso") is False:
        raise RuntimeError(
            resposta.get(
                "erro",
                "Falha na execução do auxiliar Windows.",
            )
        )

    return resposta

def carregar_pagamentos() -> list[dict]:
    if not ARQUIVO_RESULTADO.exists():
        logger.error(
            "Arquivo de resultado dos lotes não encontrado."
        )
        return []

    pagamentos = []

    with ARQUIVO_RESULTADO.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as arquivo:
        leitor = csv.DictReader(arquivo)

        colunas = {
            "id_pagamento",
            "cnpj",
            "valor",
            "vencimento",
            "status",
        }

        if not leitor.fieldnames or not colunas.issubset(
            set(leitor.fieldnames)
        ):
            logger.error(
                "O arquivo de lotes não possui todas as colunas necessárias."
            )
            return []

        for linha in leitor:
            if linha.get("status", "").strip().upper() == "APROVADO":
                pagamentos.append(linha)

    return pagamentos


def carregar_ids_erp() -> set[str]:
    ids = set()

    if not ARQUIVO_ERP.exists():
        return ids

    with ARQUIVO_ERP.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as arquivo:
        leitor = csv.DictReader(arquivo)

        for linha in leitor:
            identificador = linha.get(
                "id_pagamento",
                "",
            ).strip()

            if identificador:
                ids.add(identificador)

    return ids


def formatar_valor(valor: str) -> str:
    texto = str(valor).strip().replace(",", ".")

    try:
        numero = Decimal(texto)
    except InvalidOperation as erro:
        raise ValueError(
            f"Valor inválido: {valor}"
        ) from erro

    if not numero.is_finite() or numero <= 0:
        raise ValueError(
            f"Valor inválido: {valor}"
        )

    return f"{numero:.2f}".replace(".", ",")


def validar_pagamento(pagamento: dict) -> dict:
    identificador = pagamento.get(
        "id_pagamento",
        "",
    ).strip()

    cnpj = pagamento.get(
        "cnpj",
        "",
    ).strip()

    valor = formatar_valor(
        pagamento.get("valor", "")
    )

    vencimento = pagamento.get(
        "vencimento",
        "",
    ).strip()

    if not re.fullmatch(r"PG-\d{4}", identificador):
        raise ValueError(
            f"Identificador inválido: {identificador}"
        )

    if not re.fullmatch(
        r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}",
        cnpj,
    ):
        raise ValueError(
            f"CNPJ inválido: {cnpj}"
        )

    try:
        datetime.strptime(
            vencimento,
            "%d/%m/%Y",
        )
    except ValueError as erro:
        raise ValueError(
            f"Vencimento inválido: {vencimento}"
        ) from erro

    return {
        "id_pagamento": identificador,
        "cnpj": cnpj,
        "valor": valor,
        "vencimento": vencimento,
    }


def conferir_lancamento(identificador: str) -> bool:
    limite = time.time() + TEMPO_ESPERA

    while time.time() < limite:
        if identificador in carregar_ids_erp():
            return True

        time.sleep(0.5)

    return False


def verificar_estado_pendente(
    identificador: str,
) -> bool:
    """
    Impede uma nova tentativa quando existe um lançamento
    anterior cujo resultado ainda precisa ser conferido.
    """

    chave = f"DESKTOP:{identificador}"
    item = consultar_item(chave)

    if not item:
        return False

    status = item.get("status", "")

    if status in (
        "EM_PROCESSAMENTO",
        "PENDENTE_REVISAO",
    ):
        logger.warning(
            "Pagamento %s bloqueado para revisão. Estado: %s",
            identificador,
            status,
        )
        return True

    return False


def preparar_pagamentos(
    pagamentos: list[dict],
) -> list[dict]:
    ids_erp = carregar_ids_erp()
    pendentes = []

    for pagamento in pagamentos:
        identificador = pagamento.get(
            "id_pagamento",
            "",
        ).strip()

        if not identificador:
            logger.error(
                "Pagamento sem identificador ignorado."
            )
            continue

        chave = f"DESKTOP:{identificador}"

        if identificador in ids_erp:
            registrar_item(
                chave,
                "JA_LANCADO",
                {"id_pagamento": identificador},
            )
            continue

        if verificar_estado_pendente(identificador):
            continue

        if item_concluido(chave):
            registrar_item(
                chave,
                "PENDENTE_REVISAO",
                {
                    "id_pagamento": identificador,
                    "motivo": (
                        "Estado indica conclusão, mas o registro "
                        "não existe no CSV do ERP Desktop."
                    ),
                },
            )
            continue

        pendentes.append(pagamento)

    return pendentes


def solicitar_confirmacao(pagamento: dict) -> bool:
    identificador = pagamento["id_pagamento"]

    print()
    print("=" * 55)
    print("CONFIRMAÇÃO DE LANÇAMENTO NO ERP DESKTOP")
    print(f"ID: {identificador}")
    print(f"CNPJ: {pagamento['cnpj']}")
    print(f"Valor: R$ {pagamento['valor']}")
    print(f"Vencimento: {pagamento['vencimento']}")
    print("=" * 55)

    confirmacao = input(
        f"Digite LANÇAR {identificador} para confirmar: "
    ).strip()

    return confirmacao == f"LANÇAR {identificador}"


def preencher_pagamento(pagamento: dict) -> bool:
    """
    O auxiliar ativa o ERP, preenche os campos e envia
    o formulário após a confirmação individual do usuário.
    """

    dados = validar_pagamento(pagamento)

    logger.info(
        "Ativando ERP Desktop para o pagamento %s.",
        dados["id_pagamento"],
    )

    resposta = executar_auxiliar(
        "preencher",
        dados,
    )

    if not resposta.get("sucesso"):
        return False

    return conferir_lancamento(
        dados["id_pagamento"]
    )


def processar_desktop() -> bool:
    logger.info(
        "Iniciando integração com ERP Desktop."
    )

    pagamentos = carregar_pagamentos()

    if not pagamentos:
        logger.warning(
            "Nenhum pagamento aprovado encontrado."
        )
        return False

    pendentes = preparar_pagamentos(pagamentos)

    if not pendentes:
        logger.info(
            "Não há pagamentos pendentes para lançar."
        )
        return True

    # Teste não destrutivo: ativa o ERP e confirma
    # que a janela pode ser localizada.
    try:
        resposta = executar_auxiliar("verificar")

        logger.info(
            "ERP localizado: %s",
            resposta.get("titulo", ""),
        )

    except Exception:
        logger.exception(
            "Não foi possível localizar ou ativar o ERP Desktop."
        )
        return False

    sucesso_geral = True

    for pagamento in pendentes:
        try:
            dados = validar_pagamento(pagamento)

        except ValueError as erro:
            logger.error(
                "Pagamento inválido ignorado: %s",
                erro,
            )
            sucesso_geral = False
            continue

        identificador = dados["id_pagamento"]
        chave = f"DESKTOP:{identificador}"

        # Confere novamente se o registro já existe.
        if identificador in carregar_ids_erp():
            registrar_item(
                chave,
                "JA_LANCADO",
                {"id_pagamento": identificador},
            )
            continue

        if not solicitar_confirmacao(dados):
            registrar_item(
                chave,
                "CANCELADO_PELO_USUARIO",
                {"id_pagamento": identificador},
            )

            logger.warning(
                "Lançamento cancelado pelo usuário: %s",
                identificador,
            )

            sucesso_geral = False
            break

        registrar_item(
            chave,
            "EM_PROCESSAMENTO",
            {"id_pagamento": identificador},
        )

        try:
            sucesso = preencher_pagamento(dados)

            if sucesso:
                registrar_item(
                    chave,
                    "CONCLUIDO",
                    {
                        "id_pagamento": identificador,
                        "origem": "ERP Desktop",
                    },
                )

                logger.info(
                    "Pagamento confirmado no ERP Desktop: %s",
                    identificador,
                )

            else:
                registrar_item(
                    chave,
                    "PENDENTE_REVISAO",
                    {
                        "id_pagamento": identificador,
                        "motivo": (
                            "O registro não foi localizado no CSV "
                            "após o envio do formulário."
                        ),
                    },
                )

                logger.error(
                    "Lançamento não confirmado: %s",
                    identificador,
                )

                sucesso_geral = False
                break

        except Exception as erro:
            registrar_item(
                chave,
                "PENDENTE_REVISAO",
                {
                    "id_pagamento": identificador,
                    "erro": str(erro),
                },
            )

            logger.exception(
                "Erro ao lançar pagamento %s.",
                identificador,
            )

            sucesso_geral = False
            break

    logger.info(
        "Processamento do ERP Desktop finalizado."
    )

    return sucesso_geral
