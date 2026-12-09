"""Garde-fous : stop-loss par ligne et coupe-circuit sur la baisse du compte."""
import config


def update_drawdown(state: dict, equity: float) -> tuple[float, str]:
    """Met à jour le plus haut du compte. Renvoie (baisse depuis le plus haut, niveau)."""
    peak = max(state.get("peak_equity", equity), equity)
    state["peak_equity"] = peak
    dd = equity / peak - 1 if peak else 0.0
    if dd <= config.DRAWDOWN_EXIT:
        level = "exit"
    elif dd <= config.DRAWDOWN_PAUSE:
        level = "pause"
    else:
        level = "ok"
    return dd, level


def stop_loss_hits(positions: list[dict]) -> list[dict]:
    """positions : [{symbol, unrealized_plpc}]. Renvoie les lignes à couper."""
    return [p for p in positions if p["unrealized_plpc"] <= config.STOP_LOSS]
