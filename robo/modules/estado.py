import json
import threading
from pathlib import Path
from typing import Any


class GerenciadorEstado:
    def __init__(self, dir_estado: Path) -> None:
        self.dir_estado = dir_estado
        self.dir_estado.mkdir(parents=True, exist_ok=True)
        self.arquivo = self.dir_estado / "estado.json"
        self._lock = threading.Lock()
        self.dados: dict[str, Any] = self._carregar()

    def _carregar(self) -> dict[str, Any]:
        if self.arquivo.exists():
            try:
                with open(self.arquivo, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            "erp_lancados": {},
            "portal_aprovados": {},
            "desktop_lancados": [],
        }

    def salvar(self) -> None:
        with self._lock:
            with open(self.arquivo, "w", encoding="utf-8") as f:
                json.dump(self.dados, f, ensure_ascii=False, indent=2)

    def limpar(self) -> None:
        with self._lock:
            self.dados = {
                "erp_lancados": {},
                "portal_aprovados": {},
                "desktop_lancados": [],
            }
            if self.arquivo.exists():
                self.arquivo.unlink()
