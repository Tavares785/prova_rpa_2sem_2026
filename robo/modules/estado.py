import json
import threading
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()


def carregar_estado(caminho: Path) -> dict[str, Any]:
    with _LOCK:
        if not caminho.exists():
            return {"erp": {}, "portal": {}, "desktop": {}}
        with caminho.open("r", encoding="utf-8") as f:
            dados = json.load(f)
        dados.setdefault("erp", {})
        dados.setdefault("portal", {})
        dados.setdefault("desktop", {})
        return dados


def salvar_estado(caminho: Path, estado: dict[str, Any]) -> None:
    with _LOCK:
        caminho.parent.mkdir(parents=True, exist_ok=True)
        with caminho.open("w", encoding="utf-8") as f:
            json.dump(estado, f, ensure_ascii=False, indent=2)


def registrar_item(caminho: Path, estado: dict[str, Any], secao: str, chave: str, valor: Any) -> None:
    """Atualiza o dicionário e grava em disco atomicamente sob o mesmo lock."""
    with _LOCK:
        estado.setdefault(secao, {})[chave] = valor
        caminho.parent.mkdir(parents=True, exist_ok=True)
        with caminho.open("w", encoding="utf-8") as f:
            json.dump(estado, f, ensure_ascii=False, indent=2)


def limpar_estado(caminho: Path) -> None:
    with _LOCK:
        if caminho.exists():
            caminho.unlink()