"""Persistência e retomada de estado de execução (robo/estado/estado.json)."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

_STATE_LOCK = threading.Lock()


def default_state() -> dict[str, Any]:
    """Retorna a estrutura inicial vazia do arquivo de estado."""
    return {
        "etapas_concluidas": [],
        "erp_lancados": {},
        "portal_aprovacoes": {},
    }


def load_state(estado_dir: Path) -> dict[str, Any]:
    """Carrega o estado salvo em estado.json ou retorna estado padrão."""
    state_file = estado_dir / "estado.json"
    with _STATE_LOCK:
        if not state_file.exists():
            return default_state()
        data = json.loads(state_file.read_text(encoding="utf-8"))
        base = default_state()
        base.update(data)
        return base


def save_state(estado_dir: Path, state: dict[str, Any]) -> Path:
    """Grava o estado de forma atômica em robo/estado/estado.json."""
    estado_dir.mkdir(parents=True, exist_ok=True)
    state_file = estado_dir / "estado.json"
    tmp_file = estado_dir / "estado.json.tmp"
    with _STATE_LOCK:
        tmp_file.write_text(
            json.dumps(state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_file.replace(state_file)
    return state_file


def clear_state(estado_dir: Path) -> bool:
    """Remove o arquivo estado.json se existir. Retorna True se foi removido."""
    state_file = estado_dir / "estado.json"
    with _STATE_LOCK:
        if state_file.exists():
            state_file.unlink()
            return True
        return False
