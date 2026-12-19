import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

RAIZ_PROJETO = Path(__file__).resolve().parents[1]

if str(RAIZ_PROJETO) not in sys.path:
    sys.path.insert(0, str(RAIZ_PROJETO))

from robo.config import settings
from robo.modules.lotes import processar_lotes
from robo.modules.catalogo import processar_catalogo
from robo.modules.faturas import processar_faturas
from robo.modules.erp import processar_erp
from robo.modules.portal import processar_portal
from robo.modules.email import enviar_email
from robo.modules.desktop import processar_desktop
from robo.estado.controle import limpar_estado


def configurar_logging() -> None:
    pasta_logs = settings.SAIDA_DIR / "logs"
    pasta_logs.mkdir(parents=True, exist_ok=True)

    arquivo_log = pasta_logs / "robo.log"

    formatador = logging.Formatter(
        "%(asctime)s | %(levelname)s | "
        "%(threadName)s | %(message)s"
    )

    arquivo_handler = RotatingFileHandler(
        arquivo_log,
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    arquivo_handler.setFormatter(formatador)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatador)

    logging.basicConfig(
        level=logging.INFO,
        handlers=[arquivo_handler, console_handler],
        force=True,
    )


def exibir_configuracoes() -> bool:
    configuracoes = {
        "BOT_NAME": settings.BOT_NAME,
        "MAX_RETRIES": settings.MAX_RETRIES,
        "TIMEOUT_SEGUNDOS": settings.TIMEOUT_SEGUNDOS,
        "MODO_PRODUCAO": settings.MODO_PRODUCAO,
        "LIMITE_ALCADA": settings.LIMITE_ALCADA,
        "LIMITE_MARKETING": settings.LIMITE_MARKETING,
        "RA": settings.RA,
        "PORTAL_URL": settings.PORTAL_URL,
        "PORTAL_USUARIO": settings.PORTAL_USUARIO,
        "PORTAL_SENHA": settings.PORTAL_SENHA,
        "ERP_API_URL": settings.ERP_API_URL,
        "ERP_TOKEN": settings.ERP_TOKEN,
        "SMTP_HOST": settings.SMTP_HOST,
        "SMTP_PORT": settings.SMTP_PORT,
        "SMTP_USUARIO": settings.SMTP_USUARIO,
        "SMTP_SENHA": settings.SMTP_SENHA,
        "SMTP_REMETENTE": settings.SMTP_REMETENTE,
        "SMTP_DESTINATARIO": settings.SMTP_DESTINATARIO,
    }

    secretos = {"PORTAL_SENHA", "ERP_TOKEN", "SMTP_SENHA"}

    print("\n=== CONFIGURAÇÕES DO ROBÔ ===")

    for nome, valor in configuracoes.items():
        tipo = type(valor).__name__

        if nome in secretos:
            exibicao = "****" if valor else "Não configurado"
        elif nome in {"PORTAL_USUARIO", "SMTP_USUARIO"}:
            exibicao = "****" if valor else "Não configurado"
        else:
            exibicao = valor if valor != "" else "Não configurado"

        print(f"{nome} ({tipo}): {exibicao}")

    return True


def executar_lotes() -> bool:
    try:
        resultados = processar_lotes()
        print(
            f"\nProcessamento de lotes concluído: "
            f"{len(resultados)} registros."
        )
        return True
    except Exception:
        logging.exception("Falha durante o processamento dos lotes.")
        print("Erro ao processar lotes. Consulte o log.")
        return False


def executar_catalogo() -> bool:
    try:
        sucesso = processar_catalogo()

        if sucesso:
            print("\nCatálogo processado com sucesso!")
            print("Arquivo: robo/saida/catalogo.csv")
            return True

        print("Não foi possível concluir o catálogo. Consulte o log.")
        return False
    except Exception:
        logging.exception("Falha durante o processamento do catálogo.")
        print("Erro ao processar catálogo. Consulte o log.")
        return False


def executar_faturas() -> bool:
    try:
        sucesso = processar_faturas()

        if sucesso:
            print("\nFaturas processadas com sucesso!")
            print("Relatório: robo/saida/relatorio_faturas.xlsx")
            return True

        print("Não foi possível concluir as faturas. Consulte o log.")
        return False
    except Exception:
        logging.exception("Falha durante o processamento das faturas.")
        print("Erro ao processar faturas. Consulte o log.")
        return False


def executar_erp() -> bool:
    try:
        sucesso = processar_erp()

        if sucesso:
            print("\nIntegração com ERP concluída!")
            print("Arquivo: robo/saida/lancamentos_erp.csv")
            return True

        print("Integração com ERP terminou com pendências.")
        print("Consulte robo/saida/lancamentos_erp.csv e o log.")
        return False
    except Exception:
        logging.exception("Falha durante a integração com ERP.")
        print("Erro ao integrar ERP. Consulte o log.")
        return False


def executar_desktop() -> bool:
    try:
        sucesso = processar_desktop()

        if sucesso:
            print("\nLançamentos no ERP Desktop concluídos!")
            print("Evidências: robo/saida/evidencias_desktop/")
            return True

        print("ERP Desktop terminou com pendências.")
        print("Consulte o estado e os logs.")
        return False
    except Exception:
        logging.exception("Falha na automação do ERP Desktop.")
        print("Erro ao executar ERP Desktop. Consulte o log.")
        return False


def executar_portal() -> bool:
    try:
        sucesso = processar_portal()

        if sucesso:
            print("\nPortal processado com sucesso!")
            print("Pendências: robo/saida/portal_pendencias.csv")
            print("Aprovações: robo/saida/portal_aprovacoes.csv")
            return True

        print("Portal terminou com falhas. Consulte os relatórios e o log.")
        return False
    except Exception:
        logging.exception("Falha durante o processamento do portal.")
        print("Erro ao processar portal. Consulte o log.")
        return False


def executar_email() -> bool:
    try:
        sucesso = enviar_email()

        if sucesso:
            print("\nE-mail enviado com sucesso!")
            return True

        print("Não foi possível enviar o e-mail. Consulte o log.")
        return False
    except Exception:
        logging.exception("Falha durante o envio do e-mail.")
        print("Erro ao enviar e-mail. Consulte o log.")
        return False


def executar_tudo() -> bool:
    etapas = [
        ("Lotes", executar_lotes),
        ("Catálogo", executar_catalogo),
        ("Faturas", executar_faturas),
        ("ERP", executar_erp),
        ("Portal", executar_portal),
        ("E-mail", executar_email),
    ]

    print("\n========== AUTOMACAO COMPLETA ==========")
    print("ERP Desktop não será executado automaticamente.")

    sucesso_geral = True

    for nome, funcao in etapas:
        print(f"\n--- Iniciando: {nome} ---")

        try:
            sucesso = funcao()
        except Exception:
            logging.exception("Erro inesperado na etapa %s.", nome)
            sucesso = False

        if sucesso:
            print(f"Etapa {nome}: concluída.")
        else:
            print(f"Etapa {nome}: concluída com falhas.")
            sucesso_geral = False

    print("\n========== RESUMO DA AUTOMACAO ==========")

    if sucesso_geral:
        print("Todas as etapas da automação completa foram concluídas.")
    else:
        print("A automação terminou com uma ou mais pendências.")

    return sucesso_geral


def executar_comando(comando: str) -> bool:
    comandos = {
        "config": exibir_configuracoes,
        "lote": executar_lotes,
        "catalogo": executar_catalogo,
        "faturas": executar_faturas,
        "erp": executar_erp,
        "desktop": executar_desktop,
        "portal": executar_portal,
        "email": executar_email,
    }

    if comando not in comandos:
        print(f"Comando desconhecido: {comando}")
        return False

    try:
        resultado = comandos[comando]()
        return True if resultado is None else bool(resultado)
    except Exception:
        logging.exception("Erro ao executar o comando %s.", comando)
        print(f"Falha no comando {comando}. Consulte o log.")
        return False


def exibir_menu() -> None:
    print("\n========== CONTAFACIL BOT ==========")
    print("1 - Configurações")
    print("2 - Processar lotes")
    print("3 - Processar catálogo")
    print("4 - Processar faturas")
    print("5 - Integrar com ERP (API)")
    print("6 - Processar portal")
    print("7 - Executar automação completa")
    print("8 - Enviar e-mail")
    print("9 - Lançar pagamentos no ERP Desktop")
    print("0 - Sair")
    print("====================================")


def executar_menu() -> int:
    while True:
        exibir_menu()
        opcao = input("Escolha uma opção: ").strip()

        if opcao == "0":
            print("Encerrando o robô.")
            return 0

        comandos_menu = {
            "1": "config",
            "2": "lote",
            "3": "catalogo",
            "4": "faturas",
            "5": "erp",
            "6": "portal",
            "8": "email",
            "9": "desktop",
        }

        if opcao in comandos_menu:
            executar_comando(comandos_menu[opcao])
        elif opcao == "7":
            executar_tudo()
        else:
            print("Opção inválida. Tente novamente.")


def main() -> int:
    configurar_logging()

    argumentos = [
        argumento.strip().lower()
        for argumento in sys.argv[1:]
    ]

    if not argumentos:
        return executar_menu()

    comando = argumentos[0]

    if comando == "tudo":
        if len(argumentos) > 1:
            if argumentos[1] != "--limpar-estado":
                print("Argumento inválido para o comando tudo.")
                return 1

            try:
                limpar_estado()
                print("Estado anterior removido.")
            except Exception:
                logging.exception("Não foi possível limpar o estado.")
                print("Erro ao limpar o estado.")
                return 1

        if len(argumentos) > 2:
            print("Quantidade de argumentos inválida.")
            return 1

        return 0 if executar_tudo() else 1

    if len(argumentos) > 1:
        print("Este comando não aceita argumentos adicionais.")
        return 1

    return 0 if executar_comando(comando) else 1


if __name__ == "__main__":
    sys.exit(main())
