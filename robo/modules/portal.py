import logging
from typing import Any

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from config.settings import Settings
from modules.estado import GerenciadorEstado


def _iniciar_driver(headless: bool = True) -> webdriver.Chrome:
    opcoes = Options()
    if headless:
        opcoes.add_argument("--headless=new")
    opcoes.add_argument("--no-sandbox")
    opcoes.add_argument("--disable-dev-shm-usage")
    opcoes.add_argument("--window-size=1280,900")
    return webdriver.Chrome(options=opcoes)


def _garantir_login(driver: webdriver.Chrome, wait: WebDriverWait, cfg: Settings) -> None:
    driver.get(cfg.PORTAL_URL)
    campo_user = wait.until(EC.visibility_of_element_located((By.ID, "usuario")))
    campo_user.clear()
    campo_user.send_keys(cfg.PORTAL_USUARIO)

    campo_pass = driver.find_element(By.ID, "senha")
    campo_pass.clear()
    campo_pass.send_keys(cfg.PORTAL_SENHA)

    driver.find_element(By.ID, "entrar").click()
    wait.until(EC.url_contains("faturas.html"))


def _localizar_link_aprovacao(
    driver: webdriver.Chrome, wait: WebDriverWait, numero: str
) -> str | None:
    while True:
        wait.until(EC.visibility_of_element_located((By.ID, "conteudo")))
        info_atual = driver.find_element(By.ID, "info-pagina").text.strip()

        links = driver.find_elements(By.CSS_SELECTOR, "a.aprovar")
        for link in links:
            href = link.get_attribute("href") or ""
            if numero in href:
                return href

        btn_prox = driver.find_element(By.ID, "proxima")
        if btn_prox.get_attribute("disabled"):
            return None

        btn_prox.click()
        wait.until(
            lambda d: d.find_element(By.ID, "conteudo").is_displayed()
            and d.find_element(By.ID, "info-pagina").text.strip() != info_atual
        )


def aprovar_faturas_portal(
    faturas_validas: list[dict[str, Any]],
    cfg: Settings,
    estado: GerenciadorEstado,
    logger: logging.Logger,
) -> list[dict[str, Any]]:
    aprovados_cache = estado.dados.setdefault("portal_aprovados", {})
    pendentes = [f for f in faturas_validas if f["numero"] not in aprovados_cache]

    resultados: list[dict[str, Any]] = []
    for fat in faturas_validas:
        if fat["numero"] in aprovados_cache:
            prot = aprovados_cache[fat["numero"]].get("protocolo", "")
            logger.info(f"[Portal] {fat['numero']} ja aprovada anteriormente (protocolo={prot}).")
            resultados.append({**fat, "protocolo_portal": prot, "status_portal": "JA_APROVADA"})

    if not pendentes:
        return resultados

    driver = _iniciar_driver(headless=True)
    wait = WebDriverWait(driver, cfg.TIMEOUT_SEGUNDOS)

    try:
        _garantir_login(driver, wait, cfg)
        logger.info("[Portal] Login realizado com sucesso no Portal de Fornecedores.")
        base_faturas_url = driver.current_url

        for fat in pendentes:
            numero = fat["numero"]
            centro_custo = fat.get("centro_custo", "OPERACOES")

            if "faturas.html" not in driver.current_url:
                driver.get(base_faturas_url)

            href_aprovar = _localizar_link_aprovacao(driver, wait, numero)
            if not href_aprovar:
                logger.warning(f"[Portal] Fatura {numero} nao encontrada na listagem do portal.")
                resultados.append({**fat, "protocolo_portal": "", "status_portal": "NAO_ENCONTRADA"})
                continue

            driver.get(href_aprovar)

            wait.until(lambda d: d.find_element(By.ID, "centro-custo").is_enabled())
            wait.until(lambda d: len(Select(d.find_element(By.ID, "centro-custo")).options) > 1)

            select_cc = Select(driver.find_element(By.ID, "centro-custo"))
            opcoes_valores = [opt.get_attribute("value") or opt.text.strip() for opt in select_cc.options]
            if centro_custo in opcoes_valores:
                select_cc.select_by_value(centro_custo)
            else:
                select_cc.select_by_index(1)

            wait.until(EC.frame_to_be_available_and_switch_to_it((By.ID, "frame-observacao")))
            campo_obs = wait.until(EC.visibility_of_element_located((By.ID, "observacao")))
            campo_obs.clear()
            campo_obs.send_keys(f"Aprovado automaticamente pelo robo BPO - Fatura {numero}.")
            driver.switch_to.default_content()

            driver.find_element(By.ID, "aprovar").click()

            link_comp = wait.until(EC.visibility_of_element_located((By.ID, "link-comprovante")))
            aba_principal = driver.current_window_handle
            link_comp.click()

            wait.until(EC.number_of_windows_to_be(2))
            nova_aba = [h for h in driver.window_handles if h != aba_principal][0]
            driver.switch_to.window(nova_aba)

            try:
                el_prot = wait.until(EC.visibility_of_element_located((By.ID, "protocolo")))
                protocolo = el_prot.text.strip()
            finally:
                driver.close()
                driver.switch_to.window(aba_principal)

            aprovados_cache[numero] = {"protocolo": protocolo, "centro_custo": centro_custo}
            estado.salvar()
            logger.info(f"[Portal] {numero} aprovada (protocolo={protocolo}).")
            resultados.append({**fat, "protocolo_portal": protocolo, "status_portal": "APROVADA"})

            driver.get(base_faturas_url)

    except TimeoutException as exc:
        logger.error(f"[Portal] Timeout durante automacao Selenium: {exc}")
        raise
    finally:
        driver.quit()

    return resultados
