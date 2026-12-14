"""Módulo de extração e aprovação no Portal de Fornecedores via Selenium (Aulas 08 e 09)."""

from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urljoin

from selenium import webdriver
from selenium.common.exceptions import (
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.common.by import By
from selenium.webdriver.edge.options import Options as EdgeOptions
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from config.settings import Settings
from modules.estado import load_state, save_state
from modules.lote import normalizar_valor

PENDENCIAS_COLUNAS = ("numero", "fornecedor", "cnpj", "categoria", "valor", "vencimento")
APROVACOES_COLUNAS = ("numero", "centro_custo", "status", "protocolo")

CENTROS_CUSTO: dict[str, str] = {
    "Tecnologia": "CC-100",
    "Limpeza": "CC-200",
    "Logistica": "CC-300",
    "Escritorio": "CC-400",
    "Marketing": "CC-500",
}


def mapear_centro_custo(categoria: str) -> str:
    """Retorna o código do centro de custo a partir da categoria da fatura."""
    chave = categoria.strip()
    for nome_cat, codigo in CENTROS_CUSTO.items():
        if nome_cat.lower() == chave.lower():
            return codigo
    raise ValueError(f"Categoria sem centro de custo mapeado: {categoria!r}")


def _encontrar_chromedriver_em_cache() -> Path | None:
    """Procura o chromedriver.exe mais recente já em cache local do Selenium."""
    cache_dir = Path.home() / ".cache" / "selenium" / "chromedriver"
    if not cache_dir.exists():
        return None
    executaveis = sorted(cache_dir.glob("**/chromedriver.exe"), reverse=True)
    return executaveis[0] if executaveis else None


def criar_driver(*, headless: bool = True) -> WebDriver:
    """Inicializa WebDriver Chrome (com fallback para cache local e Edge)."""
    chrome_opts = ChromeOptions()
    if headless:
        chrome_opts.add_argument("--headless=new")
    chrome_opts.add_argument("--window-size=1280,900")
    chrome_opts.add_argument("--no-sandbox")
    chrome_opts.add_argument("--disable-dev-shm-usage")
    chrome_opts.add_argument("--disable-gpu")

    try:
        return webdriver.Chrome(options=chrome_opts)
    except WebDriverException:
        cached = _encontrar_chromedriver_em_cache()
        if cached is not None:
            try:
                return webdriver.Chrome(service=ChromeService(executable_path=str(cached)), options=chrome_opts)
            except WebDriverException:
                pass
        edge_opts = EdgeOptions()
        if headless:
            edge_opts.add_argument("--headless=new")
        edge_opts.add_argument("--window-size=1280,900")
        return webdriver.Edge(options=edge_opts)


def fazer_login_portal(
    driver: WebDriver,
    wait: WebDriverWait,
    settings: Settings,
    logger: logging.Logger,
) -> None:
    """Realiza login no Portal de Fornecedores aguardando redirecionamento para faturas.html."""
    driver.get(settings.LOGIN)

    campo_usuario = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "#usuario")))
    campo_senha = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "#senha")))
    botao_entrar = wait.until(EC.element_to_be_clickable((By.XPATH, "//button[@id='entrar']")))

    campo_usuario.clear()
    campo_usuario.send_keys(settings.CONTAS_ROBO)
    campo_senha.clear()
    campo_senha.send_keys(settings.PORTAL_SENHA)
    botao_entrar.click()

    wait.until(EC.url_contains("faturas.html"))
    wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "#conteudo")))
    logger.info("Login realizado no Portal de Fornecedores com sucesso.")


def _aguardar_pagina_tabela(wait: WebDriverWait, pagina_esperada: int) -> None:
    """Aguarda a tabela JS carregar exatamente a página solicitada."""

    def _pronta(d: WebDriver) -> bool:
        try:
            conteudo = d.find_element(By.CSS_SELECTOR, "#conteudo")
            info = d.find_element(By.CSS_SELECTOR, "#info-pagina").text.strip()
            return conteudo.is_displayed() and info.startswith(f"Pagina {pagina_esperada} ")
        except StaleElementReferenceException:
            return False

    wait.until(_pronta)


def extrair_pendencias_portal(
    driver: WebDriver,
    wait: WebDriverWait,
    logger: logging.Logger,
) -> list[dict[str, str]]:
    """Extrai todas as faturas pendentes percorrendo a paginação JS pelo botão Próxima."""
    pendencias: list[dict[str, str]] = []
    pagina_atual = 1

    while True:
        _aguardar_pagina_tabela(wait, pagina_atual)
        linhas = driver.find_elements(By.CSS_SELECTOR, "#tabela-faturas tbody tr")

        for linha in linhas:
            numero = linha.find_element(By.CSS_SELECTOR, "td.numero").text.strip()
            fornecedor = linha.find_element(By.CSS_SELECTOR, "td.fornecedor").text.strip()
            cnpj = linha.find_element(By.CSS_SELECTOR, "td.cnpj").text.strip()
            categoria = linha.find_element(By.CSS_SELECTOR, "td.categoria").text.strip()
            valor_bruto = linha.find_element(By.CSS_SELECTOR, "td.valor").text.strip()
            vencimento = linha.find_element(By.CSS_SELECTOR, "td.vencimento").text.strip()

            valor_num = normalizar_valor(valor_bruto)
            if valor_num is None:
                raise ValueError(f"Valor inválido no portal para {numero}: {valor_bruto!r}")

            pendencias.append(
                {
                    "numero": numero,
                    "fornecedor": fornecedor,
                    "cnpj": cnpj,
                    "categoria": categoria,
                    "valor": f"{valor_num:.2f}",
                    "vencimento": vencimento,
                }
            )

        logger.info("Portal página %d: %d fatura(s) extraída(s).", pagina_atual, len(linhas))

        btn_proxima = driver.find_element(By.XPATH, "//button[@id='proxima']")
        if not btn_proxima.is_enabled():
            break

        pagina_atual += 1
        btn_proxima.click()

    return pendencias


def _aprovar_uma_fatura(
    driver: WebDriver,
    wait: WebDriverWait,
    fatura: dict[str, str],
    settings: Settings,
) -> tuple[str, str]:
    """Abre aprovar.html, preenche centro de custo, iframe, confirm e lê protocolo em nova aba."""
    numero = fatura["numero"]
    centro_custo = mapear_centro_custo(fatura["categoria"])
    aprovar_url = urljoin(settings.LOGIN, f"aprovar.html?numero={quote(numero)}")

    driver.get(aprovar_url)

    select_locator = (By.XPATH, "//select[@id='centro-custo' and not(@disabled)]")
    select_el = wait.until(EC.element_to_be_clickable(select_locator))
    wait.until(
        EC.presence_of_element_located(
            (By.XPATH, f"//select[@id='centro-custo']/option[@value='{centro_custo}']")
        )
    )
    Select(select_el).select_by_value(centro_custo)

    wait.until(EC.frame_to_be_available_and_switch_to_it((By.CSS_SELECTOR, "iframe#frame-observacao")))
    try:
        obs_el = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "#observacao")))
        obs_el.clear()
        obs_el.send_keys(f"Aprovado pelo robo - RA {settings.RA}")
    finally:
        driver.switch_to.default_content()

    btn_aprovar = wait.until(EC.element_to_be_clickable((By.XPATH, "//button[@id='aprovar']")))
    btn_aprovar.click()

    alerta = wait.until(EC.alert_is_present())
    alerta.accept()

    wait.until(
        lambda d: bool(
            d.find_elements(By.XPATH, "//a[@id='link-comprovante'] | //p[@id='erro-aprovacao']")
        )
    )
    erros = driver.find_elements(By.XPATH, "//p[@id='erro-aprovacao']")
    if erros:
        raise RuntimeError(erros[0].text.strip())

    janela_original = driver.current_window_handle
    janelas_antes = set(driver.window_handles)
    link_comp = wait.until(EC.element_to_be_clickable((By.XPATH, "//a[@id='link-comprovante']")))
    link_comp.click()

    wait.until(lambda d: len(d.window_handles) > len(janelas_antes))
    novas = [h for h in driver.window_handles if h not in janelas_antes]
    driver.switch_to.window(novas[0])

    try:
        proto_el = wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "#protocolo")))
        wait.until(lambda d: bool(d.find_element(By.CSS_SELECTOR, "#protocolo").text.strip()))
        protocolo = proto_el.text.strip()
    finally:
        driver.close()
        driver.switch_to.window(janela_original)

    return centro_custo, protocolo


def _recuperar_contexto_driver(driver: WebDriver, janela_principal: str) -> None:
    """Fecha abas extras e retorna ao documento principal após falha em uma fatura."""
    try:
        driver.switch_to.default_content()
    except WebDriverException:
        pass
    try:
        handles = list(driver.window_handles)
        for handle in handles:
            if handle != janela_principal:
                driver.switch_to.window(handle)
                driver.close()
        if janela_principal in driver.window_handles:
            driver.switch_to.window(janela_principal)
    except WebDriverException:
        pass


def salvar_csv_portal(saida_path: Path, colunas: tuple[str, ...], linhas: list[dict[str, str]]) -> Path:
    """Grava arquivo CSV do portal em UTF-8 sem coluna de índice."""
    saida_path.parent.mkdir(parents=True, exist_ok=True)
    with open(saida_path, mode="w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=colunas, lineterminator="\n")
        writer.writeheader()
        writer.writerows(linhas)
    return saida_path


def processar_portal(
    settings: Settings,
    logger: logging.Logger,
    *,
    driver_factory: Callable[[], WebDriver] | None = None,
) -> dict[str, Any]:
    """Executa login, extração paginada, aprovações com idempotência e geração dos CSVs."""
    factory = (lambda: criar_driver(headless=True)) if driver_factory is None else driver_factory
    driver = factory()
    wait = WebDriverWait(driver, settings.TIMEOUT_SEGUNDOS)

    state = load_state(settings.ESTADO_DIR)
    portal_state: dict[str, dict[str, str]] = state.setdefault("portal_aprovacoes", {})

    pendencias_path = settings.SAIDA_DIR / "portal_pendencias.csv"
    aprovacoes_path = settings.SAIDA_DIR / "portal_aprovacoes.csv"

    try:
        fazer_login_portal(driver, wait, settings, logger)
        janela_principal = driver.current_window_handle

        pendencias = extrair_pendencias_portal(driver, wait, logger)
        salvar_csv_portal(pendencias_path, PENDENCIAS_COLUNAS, pendencias)
        logger.info("Pendências do portal salvas em %s (%d itens).", pendencias_path.name, len(pendencias))

        aprovacoes: list[dict[str, str]] = []
        for fatura in pendencias:
            numero = fatura["numero"]
            valor = float(fatura["valor"])

            if valor > settings.LIMITE_ALCADA:
                logger.info(
                    "Fatura %s acima da alçada (%.2f > %.2f) -> AGUARDANDO_HUMANO.",
                    numero,
                    valor,
                    settings.LIMITE_ALCADA,
                )
                aprovacoes.append(
                    {
                        "numero": numero,
                        "centro_custo": "",
                        "status": "AGUARDANDO_HUMANO",
                        "protocolo": "",
                    }
                )
                continue

            previo = portal_state.get(numero)
            if previo is not None and previo.get("status") == "APROVADA":
                logger.info("Fatura %s retomada do estado (APROVADA, protocolo=%s).", numero, previo.get("protocolo"))
                aprovacoes.append(
                    {
                        "numero": numero,
                        "centro_custo": str(previo.get("centro_custo") or ""),
                        "status": "APROVADA",
                        "protocolo": str(previo.get("protocolo") or ""),
                    }
                )
                continue

            try:
                cc, protocolo = _aprovar_uma_fatura(driver, wait, fatura, settings)
                registro = {
                    "numero": numero,
                    "centro_custo": cc,
                    "status": "APROVADA",
                    "protocolo": protocolo,
                }
                aprovacoes.append(registro)
                portal_state[numero] = {
                    "centro_custo": cc,
                    "status": "APROVADA",
                    "protocolo": protocolo,
                }
                save_state(settings.ESTADO_DIR, state)
                logger.info("Fatura %s aprovada (%s) com protocolo %s.", numero, cc, protocolo)
            except (TimeoutException, WebDriverException, RuntimeError, ValueError) as exc:
                logger.error("Falha ao aprovar fatura %s no portal: %s", numero, exc)
                _recuperar_contexto_driver(driver, janela_principal)

        salvar_csv_portal(aprovacoes_path, APROVACOES_COLUNAS, aprovacoes)
        qtd_aprovadas = sum(1 for item in aprovacoes if item["status"] == "APROVADA")
        qtd_humano = sum(1 for item in aprovacoes if item["status"] == "AGUARDANDO_HUMANO")

        logger.info(
            "Aprovações do portal salvas em %s: aprovadas=%d, aguardando_humano=%d",
            aprovacoes_path.name,
            qtd_aprovadas,
            qtd_humano,
        )
        return {
            "arquivo_pendencias": str(pendencias_path),
            "arquivo_aprovacoes": str(aprovacoes_path),
            "total_pendencias": len(pendencias),
            "aprovadas": qtd_aprovadas,
            "aguardando_humano": qtd_humano,
        }
    finally:
        driver.quit()


def executar_portal(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Extrai pendências e aprova faturas dentro do limite de alçada no portal."""
    return processar_portal(settings, logger)
