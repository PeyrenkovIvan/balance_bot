# -*- coding: utf-8 -*-
import logging, sys, pathlib, json, tempfile, os, uuid
from logging.handlers import RotatingFileHandler
from typing import Any

def setup_logging(log_path: pathlib.Path, level: str = "INFO"):
    log_path.parent.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s", "%Y-%m-%dT%H:%M:%S")
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(sh)

    fh = RotatingFileHandler(log_path, maxBytes=10*1024*1024, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)

    logging.getLogger("aiogram").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)

def jload(path: pathlib.Path, default: Any):
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default
    return default

def jsave(path: pathlib.Path, obj: Any):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except Exception:
            pass

def new_id() -> str:
    return uuid.uuid4().hex[:12]

def mask_addr(addr: str) -> str:
    if not isinstance(addr, str) or len(addr) < 8:
        return "****"
    if addr.startswith("0x") and len(addr) >= 14:
        return addr[:6] + "…" + addr[-4:]
    return addr[:4] + "…" + addr[-4:]

def is_evm_addr(s: str) -> bool:
    return isinstance(s, str) and s.startswith("0x") and len(s) == 42
