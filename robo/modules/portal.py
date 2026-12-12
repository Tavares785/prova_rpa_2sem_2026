import csv
import logging
import os
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from config.settings import Config
from modules.estado import carregar_estado, registrar_item
from modules.lote import normalizar_valor

MAPA_CENTRO_CUSTO: dict[str, str] = {
    "tecnologia": "CC-100",
    "limpeza": "CC-200",
    "logistica": "CC-300",
    "logística": "CC-300",
    "escritorio": "CC-400",
    "escritório": "CC-400",
    "marketing": "CC-500",
}


def _obter_credenciais(cfg: Config) -> tuple[str, str, str]:
    url = getattr(cfg, "portal_url", os.getenv("PORTAL_URL", "http://localhost:8000/portal/login.html"))
    if not url.endswith(".html"):
        url = url.rstrip("/") + "/login.html"
    usuario = getattr(cfg, "portal_user", getattr(cfg, "portal_usuario", os.getenv("PORTAL_USER", "")))
    senha = getattr(cfg, "portal_pass", getattr(cfg, "portal_senha", os.getenv("PORTAL_PASS", "")))
    return url, str(usuario), str(senha)


def _criar_driver(headless: bool = False) -> webdriver.Chrome:
    opts = Options()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--window-size=1280,900")
    return webdriver.Chrome(options=opts)


def _selecionar_centro_custo(sel_el, categoria: str) -> str:
    select = Select(sel_el)
    cat_norm = categoria.strip().lower()
    codigo_esperado = MAPA_CENTRO_CUSTO.get(cat_norm)

    if codigo_esperado:
        valores_disponiveis = [opt.get_attribute("value") for opt in select.options if opt.get_attribute("value")]
        if codigo_esperado in valores_disponiveis:
            select.select_by_value(codigo_esperado)
            return codigo_esperado

    for opt in select.options:
        val = opt.get_attribute("value")
        if val and (cat_norm in opt.text.strip().lower() or cat_norm in val.lower()):
            select.select_by_value(val)
            return val

    raise ValueError(f"Centro de custo não encontrado para a categoria '{categoria}'.")


def executar_portal(cfg: Config, logger: logging.Logger, aprovar: bool = True) -> tuple[Path, Path]:
    url_login, usuario, senha = _obter_credenciais(cfg)
    estado_path = cfg.estado_file
    estado = carregar_estado(estado_path)

    driver = _criar_driver(headless=False)
    wait = WebDriverWait(driver, cfg.timeout_segundos)
    faturas_extraidas: list[dict[str, str]] = []
    aprovacoes: list[dict[str, str]] = []

    try:
        # 1. Login (XPath)
        driver.get(url_login)
        wait.until(EC.presence_of_element_located((By.XPATH, "//input[@id='usuario']"))).send_keys(usuario)
        driver.find_element(By.XPATH, "//input[@id='senha']").send_keys(senha)
        driver.find_element(By.XPATH, "//button[@id='entrar']").click()
        wait.until(EC.url_contains("faturas.html"))
        logger.info("Portal | Login realizado com sucesso.")

        # 2. Extração paginada (CSS Selector)
        while True:
            wait.until(EC.visibility_of_element_located((By.ID, "conteudo")))
            linhas = driver.find_elements(By.CSS_SELECTOR, "#tabela-faturas tbody tr")
            for tr in linhas:
                valor_raw = tr.find_element(By.CSS_SELECTOR, ".valor").text.strip()
                valor_norm = normalizar_valor(valor_raw)
                valor_fmt = f"{valor_norm:.2f}" if valor_norm is not None else valor_raw

                faturas_extraidas.append(
                    {
                        "numero": tr.find_element(By.CSS_SELECTOR, ".numero").text.strip(),
                        "fornecedor": tr.find_element(By.CSS_SELECTOR, ".fornecedor").text.strip(),
                        "cnpj": tr.find_element(By.CSS_SELECTOR, ".cnpj").text.strip(),
                        "categoria": tr.find_element(By.CSS_SELECTOR, ".categoria").text.strip(),
                        "valor": valor_fmt,
                        "vencimento": tr.find_element(By.CSS_SELECTOR, ".vencimento").text.strip(),
                    }
                )

            btn_prox = driver.find_element(By.ID, "proxima")
            if btn_prox.get_attribute("disabled"):
                break
            info_antes = driver.find_element(By.ID, "info-pagina").text
            btn_prox.click()
            wait.until(lambda d: d.find_element(By.ID, "info-pagina").text != info_antes)

        logger.info("Portal | %d faturas extraídas de todas as páginas.", len(faturas_extraidas))

        # 3. Aprovações com alçada, Select, iframe, confirm e nova aba
        if aprovar:
            base_portal = url_login.rsplit("/", 1)[0]
            portal_estado = estado.setdefault("portal", {})

            for fat in faturas_extraidas:
                numero = fat["numero"]
                if numero in portal_estado:
                    logger.info("Portal | %s já processada (idempotência), pulando.", numero)
                    aprovacoes.append(portal_estado[numero])
                    continue

                valor_num = normalizar_valor(fat["valor"]) or 0.0
                if valor_num > cfg.limite_alcada:
                    logger.warning(
                        "Portal | %s acima da alçada (R$ %.2f > R$ %.2f) -> AGUARDANDO_HUMANO.",
                        numero,
                        valor_num,
                        cfg.limite_alcada,
                    )
                    reg = {
                        "numero": numero,
                        "centro_custo": "",
                        "status": "AGUARDANDO_HUMANO",
                        "protocolo": "",
                    }
                    registrar_item(estado_path, estado, "portal", numero, reg)
                    aprovacoes.append(reg)
                    continue

                try:
                    driver.get(f"{base_portal}/aprovar.html?numero={numero}")
                    wait.until(
                        lambda d: not d.find_element(By.ID, "centro-custo").get_attribute("disabled")
                        and len(Select(d.find_element(By.ID, "centro-custo")).options) > 1
                    )

                    cc_codigo = _selecionar_centro_custo(
                        driver.find_element(By.ID, "centro-custo"), fat["categoria"]
                    )

                    # Entra no iframe de observação
                    wait.until(EC.frame_to_be_available_and_switch_to_it((By.ID, "frame-observacao")))
                    textarea = wait.until(EC.presence_of_element_located((By.ID, "observacao")))
                    textarea.clear()
                    textarea.send_keys(f"Aprovado pelo robo - RA {cfg.ra_aluno}")
                    driver.switch_to.default_content()

                    # Clica em aprovar (XPath) e aceita o confirm()
                    driver.find_element(By.XPATH, "//button[@id='aprovar']").click()
                    wait.until(EC.alert_is_present())
                    driver.switch_to.alert.accept()

                    # Aguarda comprovante ou erro
                    wait.until(
                        lambda d: d.find_elements(By.ID, "link-comprovante")
                        or d.find_elements(By.ID, "erro-aprovacao")
                    )

                    erros = driver.find_elements(By.ID, "erro-aprovacao")
                    if erros:
                        msg_erro = erros[0].text.strip()
                        logger.warning("Portal | %s não aprovada: %s", numero, msg_erro)
                        continue

                    aba_principal = driver.current_window_handle
                    driver.find_element(By.ID, "link-comprovante").click()

                    wait.until(lambda d: len(d.window_handles) > 1)
                    nova_aba = [h for h in driver.window_handles if h != aba_principal][-1]
                    driver.switch_to.window(nova_aba)

                    protocolo = wait.until(EC.presence_of_element_located((By.ID, "protocolo"))).text.strip()
                    driver.close()
                    driver.switch_to.window(aba_principal)

                    reg = {
                        "numero": numero,
                        "centro_custo": cc_codigo,
                        "status": "APROVADA",
                        "protocolo": protocolo,
                    }
                    logger.info("Portal | %s aprovada (CC=%s, protocolo=%s).", numero, cc_codigo, protocolo)
                    registrar_item(estado_path, estado, "portal", numero, reg)
                    aprovacoes.append(reg)

                except Exception as exc:
                    logger.error("Portal | Falha ao aprovar fatura %s: %s", numero, exc)
                    try:
                        driver.switch_to.default_content()
                    except Exception:
                        pass
    finally:
        driver.quit()

    cfg.saida_dir.mkdir(parents=True, exist_ok=True)
    arq_pendencias = cfg.saida_dir / "portal_pendencias.csv"
    with arq_pendencias.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["numero", "fornecedor", "cnpj", "categoria", "valor", "vencimento"])
        w.writeheader()
        w.writerows(faturas_extraidas)

    arq_aprov = cfg.saida_dir / "portal_aprovacoes.csv"
    with arq_aprov.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["numero", "centro_custo", "status", "protocolo"])
        w.writeheader()
        w.writerows(aprovacoes)

    return arq_pendencias, arq_aprov