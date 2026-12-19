
import base64
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pyautogui
import pygetwindow as gw


TITULO_ERP = "ERP Legado - Contas a Pagar"

OFFSET_ID_X = 332
OFFSET_ID_Y = 126

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.3

DIRETORIO_EVIDENCIAS = (
    Path(__file__).resolve().parents[1]
    / "saida"
    / "evidencias_desktop"
)


def localizar_janela():
    janelas = [
        janela
        for janela in gw.getWindowsWithTitle(TITULO_ERP)
        if TITULO_ERP in janela.title
    ]

    if len(janelas) != 1:
        raise RuntimeError(
            f"Esperada uma janela do ERP, encontradas: {len(janelas)}."
        )

    return janelas[0]


def ativar_janela():
    janela = localizar_janela()

    if janela.isMinimized:
        janela.restore()
        time.sleep(0.5)

    janela.activate()
    time.sleep(1)

    ativa = gw.getActiveWindow()

    if ativa is None or TITULO_ERP not in ativa.title:
        raise RuntimeError(
            "Não foi possível confirmar o foco da janela do ERP."
        )

    return janela


def obter_coordenadas(janela):
    largura, altura = pyautogui.size()

    x = janela.left + OFFSET_ID_X
    y = janela.top + OFFSET_ID_Y

    if not (0 <= x < largura and 0 <= y < altura):
        raise RuntimeError(
            f"Campo ID fora da tela: ({x}, {y})."
        )

    return x, y


def colar_texto(texto):
    resultado = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            "$texto = [Console]::In.ReadToEnd(); "
            "Set-Clipboard -Value $texto",
        ],
        input=str(texto),
        capture_output=True,
        text=True,
        timeout=10,
    )

    if resultado.returncode != 0:
        raise RuntimeError(
            "Não foi possível copiar o texto para a área de transferência: "
            + resultado.stderr
        )

    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.3)


def normalizar_dados(dados):
    identificador = str(
        dados["id_pagamento"]
    ).strip().upper()

    if not re.fullmatch(r"PG-\d{4}", identificador):
        raise ValueError(
            f"Identificador inválido: {identificador}"
        )

    return {
        "id_pagamento": identificador,
        "cnpj": str(dados["cnpj"]).strip(),
        "valor": str(dados["valor"]).strip(),
        "vencimento": str(dados["vencimento"]).strip(),
    }



def capturar_com_powershell(caminho):
    caminho = str(caminho).replace("'", "''")

    comando = (
        "$ErrorActionPreference = 'Stop'; "
        "Add-Type -AssemblyName System.Drawing; "
        "Add-Type -AssemblyName System.Windows.Forms; "
        f"$arquivo = '{caminho}'; "
        "$tela = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
        "$imagem = New-Object System.Drawing.Bitmap($tela.Width, $tela.Height); "
        "$grafico = [System.Drawing.Graphics]::FromImage($imagem); "
        "$grafico.CopyFromScreen($tela.Location, "
        "[System.Drawing.Point]::Empty, $tela.Size); "
        "$imagem.Save($arquivo, "
        "[System.Drawing.Imaging.ImageFormat]::Png); "
        "$grafico.Dispose(); "
        "$imagem.Dispose(); "
        "Write-Output 'CAPTURA_OK'"
    )

    resultado = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", comando],
        capture_output=True,
        text=True,
        timeout=30,
    )

    if resultado.returncode != 0 or "CAPTURA_OK" not in resultado.stdout:
        raise RuntimeError(
            "Falha ao capturar a tela: " + resultado.stderr
        )

    if not Path(caminho).exists():
        raise RuntimeError("O arquivo de captura não foi criado.")


def salvar_evidencia(identificador, etapa):
    DIRETORIO_EVIDENCIAS.mkdir(
        parents=True,
        exist_ok=True,
    )

    nome = (
        f"{identificador}_{etapa}_"
        f"{time.strftime('%Y%m%d_%H%M%S')}.png"
    )

    caminho = DIRETORIO_EVIDENCIAS / nome

    capturar_com_powershell(caminho)

    if not caminho.exists() or caminho.stat().st_size == 0:
        raise RuntimeError(
            "A captura de tela não foi salva corretamente."
        )

    return str(caminho)


def verificar():
    janela = ativar_janela()
    x, y = obter_coordenadas(janela)

    print(json.dumps({
        "sucesso": True,
        "titulo": janela.title,
        "esquerda": janela.left,
        "topo": janela.top,
        "largura": janela.width,
        "altura": janela.height,
        "campo_id_x": x,
        "campo_id_y": y,
        "resolucao": list(pyautogui.size()),
        "janela_ativa": True,
    }, ensure_ascii=False))


def preencher_campos(dados):
    dados = normalizar_dados(dados)

    janela = ativar_janela()
    x, y = obter_coordenadas(janela)

    campos = [
        dados["id_pagamento"],
        dados["cnpj"],
        dados["valor"],
        dados["vencimento"],
    ]

    pyautogui.click(x, y)
    time.sleep(0.3)

    for indice, conteudo in enumerate(campos):
        pyautogui.hotkey("ctrl", "a")
        time.sleep(0.1)

        pyautogui.press("backspace")
        time.sleep(0.1)

        colar_texto(conteudo)

        if indice < len(campos) - 1:
            pyautogui.press("tab")
            time.sleep(0.2)

    ativa = gw.getActiveWindow()

    if ativa is None or TITULO_ERP not in ativa.title:
        raise RuntimeError(
            "Foco perdido durante o preenchimento."
        )

    return dados["id_pagamento"]


def testar_preenchimento(dados):
    identificador = preencher_campos(dados)

    caminho = salvar_evidencia(
        identificador,
        "teste_preenchimento",
    )

    print(json.dumps({
        "sucesso": True,
        "teste": True,
        "mensagem": (
            "Campos preenchidos por colagem. "
            "Nenhum registro foi enviado."
        ),
        "id_pagamento": identificador,
        "evidencia": caminho,
    }, ensure_ascii=False))


def preencher_e_enviar(dados):
    identificador = preencher_campos(dados)

    salvar_evidencia(
        identificador,
        "antes_salvar",
    )

    pyautogui.press("tab")
    time.sleep(0.5)

    pyautogui.press("space")
    time.sleep(1)

    ativa = gw.getActiveWindow()

    if ativa is None or TITULO_ERP not in ativa.title:
        raise RuntimeError(
            "A janela do ERP perdeu o foco após o envio."
        )

    print(json.dumps({
        "sucesso": True,
        "id_pagamento": identificador,
        "acao": "botao_salvar_acionado",
    }, ensure_ascii=False))


def main():
    if len(sys.argv) < 2:
        raise RuntimeError("Informe a operação.")

    operacao = sys.argv[1]

    if operacao == "capturar_tela":
        janela = ativar_janela()

        DIRETORIO_EVIDENCIAS.mkdir(
            parents=True,
            exist_ok=True,
        )

        caminho = DIRETORIO_EVIDENCIAS / (
            f"ERP_desktop_{time.strftime('%Y%m%d_%H%M%S')}.png"
        )

        capturar_com_powershell(caminho)

        print(json.dumps({
            "sucesso": True,
            "evidencia": str(caminho),
            "janela": janela.title,
        }, ensure_ascii=False))
        return

    if operacao == "verificar":
        verificar()
        return

    if operacao in ("preencher", "testar_preenchimento"):
        if len(sys.argv) != 3:
            raise RuntimeError(
                "Dados do pagamento não informados."
            )

        conteudo = base64.b64decode(sys.argv[2])
        dados = json.loads(conteudo.decode("utf-8"))

        if operacao == "testar_preenchimento":
            testar_preenchimento(dados)
        else:
            preencher_e_enviar(dados)

        return

    raise RuntimeError(
        f"Operação desconhecida: {operacao}"
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as erro:
        print(json.dumps({
            "sucesso": False,
            "erro": str(erro),
        }, ensure_ascii=False))
        sys.exit(1)
