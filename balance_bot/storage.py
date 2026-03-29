# -*- coding: utf-8 -*-
import pathlib
from typing import Dict, Any, Optional, List
import utils
import logging
import threading

logger = logging.getLogger("storage")
_lock = threading.Lock()

_DATA: Dict[str, Any] = {}
_STATE: Dict[str, Any] = {}
_KEYS: Dict[str, Any] = {}

DEFAULT_DATA = {
    "polling": {
        "interval_sec": 120,
        "min_abs_change": 0.001,
        "min_pct_change": 0.1,
        "only_decrease": False,
        "cooldown_sec": 300,
        "only_changed": True
    },
    "targets": [],
    "rpc_overrides": {},
    "explorers": {
        "ethereum": "https://etherscan.io",
        "arbitrum": "https://arbiscan.io",
        "optimism": "https://optimistic.etherscan.io",
        "base":     "https://basescan.org",
        "bsc":      "https://bscscan.com",
        "polygon":  "https://polygonscan.com",
        "avalanche":"https://snowtrace.io",
        "fantom":   "https://ftmscan.com",
        "gnosis":   "https://gnosisscan.io",
        "cronos":   "https://cronoscan.com",
        "zksync":   "https://explorer.zksync.io",
        "linea":    "https://lineascan.build",
        "scroll":   "https://scrollscan.com",
        "mantle":   "https://explorer.mantle.xyz",
        "opbnb":    "https://opbnbscan.com",
        "kava":     "https://kavascan.com",
        "celo":     "https://celoscan.io",
        "moonbeam": "https://moonscan.io",
        "moonriver":"https://moonriver.moonscan.io",
        "aurora":   "https://explorer.aurora.dev",
        "telos":    "https://teloscan.io",
        "harmony":  "https://explorer.harmony.one",
        "sol":      "https://explorer.solana.com"
    }
}

def load_keys(path: pathlib.Path) -> Dict[str, Any]:
    global _KEYS
    _KEYS = utils.jload(path, {"telegram_bot_token": ""})
    if not _KEYS.get("telegram_bot_token"):
        raise RuntimeError("keys.json: укажи telegram_bot_token")
    logger.info("keys loaded")
    return _KEYS

def load_or_init_data(path: pathlib.Path) -> Dict[str, Any]:
    global _DATA
    _DATA = utils.jload(path, DEFAULT_DATA)
    _DATA.setdefault("targets", [])
    _DATA.setdefault("polling", DEFAULT_DATA["polling"].copy())
    _DATA.setdefault("rpc_overrides", {})
    _DATA.setdefault("explorers", DEFAULT_DATA["explorers"].copy())
    _DATA["_path"] = str(path)
    logger.info("data loaded: targets=%d", len(_DATA["targets"]))
    return _DATA

def save_data(data: Optional[Dict[str, Any]] = None):
    with _lock:
        d = data if data is not None else _DATA
        path = pathlib.Path(d.get("_path") or "data.json")
        dd = {k:v for k,v in d.items() if k != "_path"}
        utils.jsave(path, dd)
        logger.info("data saved: targets=%d", len(dd.get("targets", [])))

def get_data() -> Dict[str, Any]:
    return _DATA

def load_or_init_state(path: pathlib.Path) -> Dict[str, Any]:
    global _STATE
    _STATE = utils.jload(path, {})
    _STATE["_path"] = str(path)
    logger.info("state loaded: %d keys", len([k for k in _STATE.keys() if not k.startswith("_")]))
    return _STATE

def save_state(state: Optional[Dict[str, Any]] = None):
    with _lock:
        s = state if state is not None else _STATE
        path = pathlib.Path(s.get("_path") or "state.json")
        ss = {k:v for k,v in s.items() if k != "_path"}
        utils.jsave(path, ss)
        logger.debug("state saved: %d keys", len(ss))

def get_state() -> Dict[str, Any]:
    return _STATE

# chat scoped
def targets_for_chat(chat_id: int, topic_id: Optional[int]) -> List[Dict[str,Any]]:
    res = []
    for t in _DATA.get("targets", []):
        dest = t.get("dest", {})
        if dest.get("chat_id") == chat_id and dest.get("topic_id") == topic_id:
            res.append(t)
    return res

def add_target(t: Dict[str,Any]) -> None:
    t.setdefault("enabled", True)
    _DATA.setdefault("targets", []).append(t)
    save_data()

def remove_target_by_id(tid: str) -> bool:
    arr = _DATA.get("targets", [])
    for i, t in enumerate(arr):
        if t.get("id") == tid:
            arr.pop(i)
            save_data()
            return True
    return False

def toggle_target_by_id(tid: str, enabled: bool) -> bool:
    for t in _DATA.get("targets", []):
        if t.get("id") == tid:
            t["enabled"] = bool(enabled)
            save_data()
            return True
    return False

def remove_all_for_chat(chat_id: int, topic_id: Optional[int]) -> int:
    before = len(_DATA.get("targets", []))
    _DATA["targets"] = [
        t for t in _DATA.get("targets", [])
        if not (t.get("dest", {}).get("chat_id") == chat_id and t.get("dest", {}).get("topic_id") == topic_id)
    ]
    save_data()
    return before - len(_DATA["targets"])

def set_enabled_for_chat(chat_id: int, topic_id: Optional[int], enabled: bool) -> int:
    cnt = 0
    for t in _DATA.get("targets", []):
        d = t.get("dest", {})
        if d.get("chat_id") == chat_id and d.get("topic_id") == topic_id:
            if t.get("enabled", True) != bool(enabled):
                t["enabled"] = bool(enabled)
                cnt += 1
    if cnt:
        save_data()
    return cnt
