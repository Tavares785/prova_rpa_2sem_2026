
import csv
import logging
from pathlib import Path
from typing import Any
from urllib.parse import quote

from selenium import webdriver
from selenium.common.exceptions import (
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from robo.config import settings
from robo.estado.controle import consultar_item, registrar_item


logger = logging.getLogger(__name__)

CENTROS_CUSTO = {
    "Tecnologia": "CC-100",
    "Limpeza": "CC-200",
    "Logistica": "CC-300",
    "Escritorio": "CC-400",
    "Marketing": "CC-500",
}

COLUNAS_PENDENCIAS = [
    "numero", "fornecedor", "cnpj",
    "categoria", "valor", "vencimento",
]

COLUNAS_APROVACOES = [
    "numero", "centro_custo", "status", "protocolo",
]


def criar_driver() -> webdriver.Chrome:
    """Cria o navegador Chrome em modo headless."""

    opcoes = webdriver.ChromeOptions()
    opcoes.add_argument("--headless=new")
    opcoes.add_argument("--no-sandbox")
    opcoes.add_argument("--disable-dev-shm-usage")
    opcoes.add_argument("--disable-gpu")
    opcoes.add_argument("--window-size=1366,900")

    return webdriver.Chrome(options=opcoes)


def converter_valor_portal(valor: str) -> float:
    """Converte valores monetários brasileiros para float."""

    valor = valor.strip().replace("R$", "").replace(" ", "")

    if "," in valor:
        valor = valor.replace(".", "").replace(",", ".")

    return float(valor)


def salvar_csv(
    caminho: Path,
    colunas: list[str],
    registros: list[dict[str, Any]],
) -> None:
    """Salva os dados em CSV separado por vírgula."""

    caminho.parent.mkdir(parents=True, exist_ok=True)

    with open(caminho, "w", newline="", encoding="utf-8") as arquivo:
        escritor = csv.DictWriter(
            arquivo,
            fieldnames=colunas,
            extrasaction="ignore",
        )
        escritor.writeheader()
        escritor.writerows(registros)


def fazer_login(
    driver: webdriver.Chrome,
    espera: WebDriverWait,
) -> None:
    """Realiza o login no portal."""

    url = settings.PORTAL_URL.rstrip("/") + "/portal/login.html"
    driver.get(url)

    usuario = espera.until(
        EC.visibility_of_element_located((By.ID, "usuario"))
    )
    senha = driver.find_element(By.ID, "senha")

    usuario.clear()
    usuario.send_keys(settings.PORTAL_USUARIO)

    senha.clear()
    senha.send_keys(settings.PORTAL_SENHA)

    driver.find_element(By.ID, "entrar").click()

    espera.until(EC.url_contains("faturas.html"))

    logger.info("Login no portal realizado.")


def extrair_pendencias(
    driver: webdriver.Chrome,
    espera: WebDriverWait,
) -> list[dict[str, Any]]:
    """Percorre todas as páginas e extrai as faturas."""

    url = settings.PORTAL_URL.rstrip("/") + "/portal/faturas.html"
    driver.get(url)

    espera.until(
        EC.visibility_of_element_located((By.ID, "conteudo"))
    )

    registros = []

    while True:
        espera.until(
            EC.invisibility_of_element_located((By.ID, "carregando"))
        )

        linhas = espera.until(
            EC.presence_of_all_elements_located(
                (By.CSS_SELECTOR, "#tabela-faturas tbody tr")
            )
        )

        for linha in linhas:
            try:
                numero = linha.find_element(By.CLASS_NAME, "numero").text.strip()
                fornecedor = linha.find_element(By.CLASS_NAME, "fornecedor").text.strip()
                cnpj = linha.find_element(By.CLASS_NAME, "cnpj").text.strip()
                categoria = linha.find_element(By.CLASS_NAME, "categoria").text.strip()
                valor_texto = linha.find_element(By.CLASS_NAME, "valor").text
                vencimento = linha.find_element(By.CLASS_NAME, "vencimento").text.strip()

                valor = converter_valor_portal(valor_texto)

                registros.append({
                    "numero": numero,
                    "fornecedor": fornecedor,
                    "cnpj": cnpj,
                    "categoria": categoria,
                    "valor": f"{valor:.2f}",
                    "vencimento": vencimento,
                    "_valor_numerico": valor,
                })

            except (ValueError, WebDriverException):
                logger.exception("Erro ao extrair uma fatura.")

        botao = driver.find_element(By.ID, "proxima")

        if not botao.is_enabled():
            break

        primeira_linha = linhas[0]
        botao.click()

        espera.until(EC.staleness_of(primeira_linha))
        espera.until(
            EC.invisibility_of_element_located((By.ID, "carregando"))
        )

    logger.info("Total de faturas extraídas: %s.", len(registros))
    return registros


def aprovar_fatura(
    driver: webdriver.Chrome,
    espera: WebDriverWait,
    fatura: dict[str, Any],
    centro_custo: str,
) -> str:
    """Aprova uma fatura e consulta seu protocolo."""

    numero = fatura["numero"]
    url = (
        settings.PORTAL_URL.rstrip("/")
        + "/portal/aprovar.html?numero="
        + quote(numero)
    )
    driver.get(url)

    seletor = espera.until(
        EC.element_to_be_clickable((By.ID, "centro-custo"))
    )

    # O servidor habilita o seletor somente depois de carregar os centros.
    espera.until(
        lambda navegador: seletor.is_enabled()
        and len(seletor.find_elements(By.TAG_NAME, "option")) > 1
    )

    Select(seletor).select_by_value(centro_custo)

    espera.until(
        EC.frame_to_be_available_and_switch_to_it(
            (By.ID, "frame-observacao")
        )
    )

    observacao = espera.until(
        EC.visibility_of_element_located((By.ID, "observacao"))
    )
    observacao.clear()
    observacao.send_keys(
        f"Aprovado pelo robo - RA {settings.RA}"
    )

    driver.switch_to.default_content()

    driver.find_element(By.ID, "aprovar").click()

    alerta = espera.until(EC.alert_is_present())
    alerta.accept()

    link = espera.until(
        EC.element_to_be_clickable((By.ID, "link-comprovante"))
    )

    janela_original = driver.current_window_handle
    janelas_anteriores = set(driver.window_handles)

    link.click()

    espera.until(
        lambda navegador: len(navegador.window_handles)
        > len(janelas_anteriores)
    )

    nova_janela = next(
        janela for janela in driver.window_handles
        if janela not in janelas_anteriores
    )

    driver.switch_to.window(nova_janela)

    protocolo = espera.until(
        EC.visibility_of_element_located((By.ID, "protocolo"))
    ).text.strip()

    driver.close()
    driver.switch_to.window(janela_original)

    if not protocolo:
        raise ValueError(f"Protocolo não encontrado para {numero}.")

    return protocolo


def processar_aprovacoes(
    driver: webdriver.Chrome,
    espera: WebDriverWait,
    pendencias: list[dict[str, Any]],
) -> list[dict[str, str]]:
    """Processa as aprovações individualmente e salva o estado."""

    resultados = []

    for fatura in pendencias:
        numero = fatura["numero"]
        chave = f"PORTAL:{numero}"

        try:
            estado = consultar_item(chave)

            if estado and estado.get("status") in (
                "APROVADA",
                "AGUARDANDO_HUMANO",
            ):
                detalhes = estado.get("detalhes", {})

                resultados.append({
                    "numero": numero,
                    "centro_custo": detalhes.get("centro_custo", ""),
                    "status": estado["status"],
                    "protocolo": detalhes.get("protocolo", ""),
                })
                continue

            valor = float(fatura["_valor_numerico"])

            if valor > settings.LIMITE_ALCADA:
                resultado = {
                    "numero": numero,
                    "centro_custo": "",
                    "status": "AGUARDANDO_HUMANO",
                    "protocolo": "",
                }

                registrar_item(
                    chave,
                    "AGUARDANDO_HUMANO",
                    {"centro_custo": "", "protocolo": ""},
                )
                resultados.append(resultado)

                logger.warning(
                    "Fatura %s acima do limite. Exige aprovação humana.",
                    numero,
                )
                continue

            categoria = fatura["categoria"]
            centro = CENTROS_CUSTO.get(categoria)

            if not centro:
                raise ValueError(
                    f"Categoria sem centro de custo: {categoria}"
                )

            protocolo = aprovar_fatura(
                driver, espera, fatura, centro
            )

            resultado = {
                "numero": numero,
                "centro_custo": centro,
                "status": "APROVADA",
                "protocolo": protocolo,
            }

            registrar_item(
                chave,
                "APROVADA",
                {
                    "centro_custo": centro,
                    "protocolo": protocolo,
                },
            )

            resultados.append(resultado)

            logger.info(
                "Fatura %s aprovada. Protocolo: %s.",
                numero,
                protocolo,
            )

        except Exception:
            logger.exception(
                "Falha ao processar a fatura %s.",
                numero,
            )
            resultados.append({
                "numero": numero,
                "centro_custo": "",
                "status": "FALHA",
                "protocolo": "",
            })

    return resultados


def processar_portal() -> bool:
    """Executa a automação completa do portal."""

    driver = None

    try:
        if not settings.PORTAL_USUARIO or not settings.PORTAL_SENHA:
            logger.error("Credenciais do portal não configuradas.")
            return False

        if not settings.RA:
            logger.error("RA não configurado.")
            return False

        driver = criar_driver()
        espera = WebDriverWait(driver, settings.TIMEOUT_SEGUNDOS)

        fazer_login(driver, espera)

        pendencias = extrair_pendencias(driver, espera)

        salvar_csv(
            settings.SAIDA_DIR / "portal_pendencias.csv",
            COLUNAS_PENDENCIAS,
            pendencias,
        )

        resultados = processar_aprovacoes(
            driver, espera, pendencias
        )

        salvar_csv(
            settings.SAIDA_DIR / "portal_aprovacoes.csv",
            COLUNAS_APROVACOES,
            resultados,
        )

        aprovadas = sum(
            item["status"] == "APROVADA" for item in resultados
        )
        aguardando = sum(
            item["status"] == "AGUARDANDO_HUMANO"
            for item in resultados
        )
        falhas = sum(
            item["status"] == "FALHA" for item in resultados
        )

        logger.info(
            "Portal finalizado: %s aprovadas, %s aguardando humano, "
            "%s falhas.",
            aprovadas,
            aguardando,
            falhas,
        )

        return falhas == 0

    except Exception:
        logger.exception("Erro geral no processamento do portal.")
        return False

    finally:
        if driver is not None:
            driver.quit()
            logger.info("Navegador encerrado.")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(threadName)s %(message)s",
    )
    raise SystemExit(0 if processar_portal() else 1)
