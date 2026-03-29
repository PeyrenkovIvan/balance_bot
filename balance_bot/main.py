#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import asyncio, sys, pathlib, logging, time, urllib.parse
from typing import Dict, Any, Optional, Tuple, List
import requests

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

import utils, storage

HERE = pathlib.Path(__file__).parent.resolve()

# ---------- logging ----------
utils.setup_logging(HERE / "logs" / "balance-bot.log")
logger = logging.getLogger("monitor")
logger.info("starting...")

# ---------- chains / rpc ----------
CHAINS = {
    "evm": {
        "ethereum": { "rpc": "https://ethereum.publicnode.com",      "native_symbol":"ETH",   "native_decimals":18 },
        "arbitrum": { "rpc": "https://arbitrum-one.publicnode.com",  "native_symbol":"ETH",   "native_decimals":18 },
        "optimism": { "rpc": "https://optimism.publicnode.com",      "native_symbol":"ETH",   "native_decimals":18 },
        "base":     { "rpc": "https://base.publicnode.com",          "native_symbol":"ETH",   "native_decimals":18 },
        "bsc":      { "rpc": "https://bsc.publicnode.com",           "native_symbol":"BNB",   "native_decimals":18 },
        "polygon":  { "rpc": "https://polygon-bor.publicnode.com",   "native_symbol":"MATIC", "native_decimals":18 },
        "avalanche":{ "rpc": "https://avalanche-c-chain.publicnode.com", "native_symbol":"AVAX","native_decimals":18 },
        "fantom":   { "rpc": "https://fantom.publicnode.com",        "native_symbol":"FTM",   "native_decimals":18 },
        "gnosis":   { "rpc": "https://gnosis.publicnode.com",        "native_symbol":"xDAI",  "native_decimals":18 },
        "cronos":   { "rpc": "https://cronos-evm.publicnode.com",    "native_symbol":"CRO",   "native_decimals":18 },
        "zksync":   { "rpc": "https://mainnet.era.zksync.io",        "native_symbol":"ETH",   "native_decimals":18 },
        "linea":    { "rpc": "https://linea.blockpi.network/v1/rpc/public", "native_symbol":"ETH", "native_decimals":18 },
        "scroll":   { "rpc": "https://rpc.scroll.io",                "native_symbol":"ETH",   "native_decimals":18 },
        "celo":     { "rpc": "https://forno.celo.org",               "native_symbol":"CELO",  "native_decimals":18 },
        "aurora":   { "rpc": "https://mainnet.aurora.dev",           "native_symbol":"ETH",   "native_decimals":18 },
        "telos":    { "rpc": "https://mainnet.telos.net/evm",        "native_symbol":"TLOS",  "native_decimals":18 },
        "harmony":  { "rpc": "https://api.harmony.one",              "native_symbol":"ONE",   "native_decimals":18 },
    },
    "solana": {"sol": {"rpc":"https://api.mainnet-beta.solana.com", "native_symbol":"SOL", "native_decimals":9}}
}

PRESET_OVERRIDES = {
    "arbitrum": "https://arbitrum-one.blastapi.io/12e53c20-f2c5-4bb7-9bae-2147d8e6e353",
    "avalanche": "https://ava-mainnet.blastapi.io/c5a3ca51-11e7-4fad-8586-da248aa1455f/ext/bc/C/rpc",
    "base": "https://base-mainnet.blastapi.io/4691c240-6dbc-43b0-a6e7-ec506bb6560d",
    "bsc": "https://rough-wispy-dawn.bsc.quiknode.pro/57517f8fe42cfc66a51891f0d1e4573a41c63cb4",
    "zksync": "https://zksync-mainnet.g.alchemy.com/v2/Y36bjUXOQBCrp-cNwrlFz",
    "ethereum": "https://cool-nameless-spree.quiknode.pro/7604f9ed39c91ee8f638fd02a0eecbd1cc131e77",
    "linea": "https://summer-multi-water.linea-mainnet.quiknode.pro/f8af11dfbcf167f15e417f47a1d98b39b0dbf1a2/",
}

def rpc_for(ttype: str, net: str, data: Dict[str,Any]) -> str:
    if ttype == "evm":
        return data.get("rpc_overrides", {}).get(net) or PRESET_OVERRIDES.get(net) or CHAINS["evm"][net]["rpc"]
    if ttype == "solana":
        return CHAINS["solana"]["sol"]["rpc"]
    raise RuntimeError("unsupported type")

# ---------- быстрый HTTP слой: 20 req/s на RPC (параллельно) ----------
class FastHTTP:
    def __init__(self):
        self._sem_by_host: dict[str, asyncio.Semaphore] = {}
        self._lock = asyncio.Lock()

    async def _sem_for(self, url: str) -> asyncio.Semaphore:
        host = urllib.parse.urlsplit(url).netloc
        async with self._lock:
            if host not in self._sem_by_host:
                # до 20 одновременных запросов на хост
                self._sem_by_host[host] = asyncio.Semaphore(20)
            return self._sem_by_host[host]

    async def post_json(self, url: str, payload: dict, timeout: int = 20) -> dict:
        sem = await self._sem_for(url)
        async with sem:
            # requests — sync; гоняем его в пул через to_thread
            def _do():
                r = requests.post(url, json=payload, timeout=timeout)
                r.raise_for_status()
                return r.json()
            return await asyncio.to_thread(_do)

HTTP = FastHTTP()

async def evm_call(rpc: str, method: str, params: list[Any]) -> Any:
    return (await HTTP.post_json(rpc, {"jsonrpc":"2.0","id":1,"method":method,"params":params}))["result"]

async def sol_call(rpc: str, method: str, params: list[Any]) -> Any:
    return (await HTTP.post_json(rpc, {"jsonrpc":"2.0","id":1,"method":method,"params":params}))["result"]

# --- balances & decimals ---
ERC20_DECIMALS_CACHE: Dict[str, int] = {}
SPL_DECIMALS_CACHE: Dict[str, int] = {}

async def evm_get_balance_native(rpc: str, address: str) -> float:
    wei = int(await evm_call(rpc, "eth_getBalance", [address, "latest"]), 16)
    return wei / 10**18

async def evm_get_erc20_decimals(rpc: str, token: str) -> int:
    t = token.lower()
    if t in ERC20_DECIMALS_CACHE: return ERC20_DECIMALS_CACHE[t]
    try:
        raw = await evm_call(rpc, "eth_call", [{"to":token,"data":"0x313ce567"}, "latest"])
        dec = int(raw, 16)
    except Exception:
        dec = 18
    ERC20_DECIMALS_CACHE[t] = dec
    return dec

async def evm_get_balance_erc20(rpc: str, token: str, wallet: str, decimals: int|None=None) -> float:
    dec = decimals if decimals is not None else await evm_get_erc20_decimals(rpc, token)
    data = "0x70a08231" + "0"*24 + wallet.lower().replace("0x","")
    bal = int(await evm_call(rpc, "eth_call", [{"to":token,"data":data}, "latest"]), 16)
    return bal / (10**dec)

async def sol_get_balance_native(rpc: str, address: str) -> float:
    lamports = (await sol_call(rpc, "getBalance", [address]))["value"]
    return lamports / 10**9

async def sol_get_spl_decimals(rpc: str, mint: str) -> int:
    if mint in SPL_DECIMALS_CACHE: return SPL_DECIMALS_CACHE[mint]
    try:
        dec = int((await sol_call(rpc, "getMint", [mint, {"commitment":"finalized"}]))["value"]["decimals"])
    except Exception:
        try:
            dec = int((await sol_call(rpc, "getTokenSupply", [mint]))["value"]["decimals"])
        except Exception:
            dec = 9
    SPL_DECIMALS_CACHE[mint] = dec
    return dec

async def sol_get_balance_spl(rpc: str, wallet: str, mint: str, decimals: int|None=None) -> float:
    res = await sol_call(rpc, "getTokenAccountsByOwner",
                         [wallet, {"mint": mint}, {"encoding":"jsonParsed"}])
    dec = decimals if decimals is not None else await sol_get_spl_decimals(rpc, mint)
    amount = 0
    for acc in res["value"]:
        amount += int(acc["account"]["data"]["parsed"]["info"]["tokenAmount"]["amount"])
    return amount / (10**dec)

def explorer_link(data: Dict[str,Any], ttype: str, net: str, wallet: str) -> str:
    ex = data.get("explorers", {})
    if ttype == "evm":
        base = ex.get(net) or storage.DEFAULT_DATA["explorers"].get(net) or "https://etherscan.io"
        return f"{base}/address/{wallet}"
    if ttype == "solana":
        base = ex.get("sol") or storage.DEFAULT_DATA["explorers"]["sol"]
        return f"{base}/{wallet}"
    return ""

def state_key(target: Dict[str,Any], item: Dict[str,Any]) -> str:
    dest = target.get("dest", {})
    token_id = item.get("address","") if item.get("kind") == "erc20" else (item.get("mint","") if item.get("kind")=="spl" else "")
    return f"{dest.get('chat_id')}|{dest.get('topic_id')}|{target['type']}|{target['network']}|{target['wallet'].lower()}|{item.get('kind')}|{token_id}"

def should_alert(prev: Optional[Dict[str, Any]], new_amt: float, cfg: Dict[str,Any]) -> Tuple[bool, Dict[str, Any]]:
    now = int(time.time())
    min_abs = float(cfg.get("min_abs_change", 0.0))
    min_pct = float(cfg.get("min_pct_change", 0.0))
    cooldown = int(cfg.get("cooldown_sec", 0))
    only_decrease = bool(cfg.get("only_decrease", False))
    only_changed = bool(cfg.get("only_changed", True))
    EPS = 1e-12
    if prev is None:
        return True, {"amount": new_amt, "ts": now, "last_alert_ts": now}
    delta = new_amt - float(prev.get("amount", 0.0))
    pct = 0.0 if float(prev.get("amount", 0.0)) == 0.0 else (delta / float(prev["amount"])) * 100.0
    if only_changed and abs(delta) <= EPS:   return False, {**prev, "amount": new_amt, "ts": now}
    if only_decrease and delta >= 0:         return False, {**prev, "amount": new_amt, "ts": now}
    if abs(delta) < max(min_abs, EPS) and abs(pct) < min_pct:
        return False, {**prev, "amount": new_amt, "ts": now}
    if cooldown > 0 and now - int(prev.get("last_alert_ts", 0)) < cooldown:
        return False, {**prev, "amount": new_amt, "ts": now}
    return True, {"amount": new_amt, "ts": now, "last_alert_ts": now}

def format_alert(target: Dict[str,Any], item: Dict[str,Any], symbol: str, new_amt: float, prev_amt: Optional[float], linkified: str) -> str:
    ttype = target["type"].upper(); net = target["network"]; wal = target["wallet"]
    w_short = utils.mask_addr(wal)
    if prev_amt is None:
        body = f"<b>{symbol}</b>: {linkified}"
    else:
        delta = new_amt - prev_amt
        sign = "➖" if delta < 0 else "➕"
        pct = 0.0 if prev_amt == 0 else (delta / prev_amt) * 100.0
        body = f"<b>{symbol}</b>: {linkified}  {sign} {abs(delta):,.6f} ({pct:+.2f}%)"
    return f"🧭 <b>{ttype} / {net}</b>\n👛 <code>{w_short}</code>\n{body}"

# ---------- monitor (конкурентный опрос) ----------
async def poll_once_and_alert(bot: Bot, force=False):
    data = storage.get_data()
    state = storage.get_state()
    cfg = data.get("polling", {})

    jobs: List[asyncio.Task] = []

    async def handle_one(target: Dict[str,Any], item: Dict[str,Any]):
        try:
            ttype = target["type"]; net = target["network"]; wal = target["wallet"]
            rpc = rpc_for(ttype, net, data)
            k = state_key(target, item); prev = state.get(k)

            if ttype == "evm":
                if item["kind"] == "native":
                    raw = await evm_get_balance_native(rpc, wal); symbol = CHAINS["evm"][net]["native_symbol"]
                elif item["kind"] == "erc20":
                    raw = await evm_get_balance_erc20(rpc, item["address"], wal, item.get("decimals")); symbol = item.get("symbol") or "TOKEN"
                else: return
            elif ttype == "solana":
                if item["kind"] == "native":
                    raw = await sol_get_balance_native(rpc, wal); symbol = CHAINS["solana"]["sol"]["native_symbol"]
                elif item["kind"] == "spl":
                    raw = await sol_get_balance_spl(rpc, wal, item["mint"], item.get("decimals")); symbol = item.get("symbol") or "SPL"
                else: return
            else: return

            amt = float(raw)
            should, upd = should_alert(prev, amt, cfg)
            if should or force or prev is None:
                link = explorer_link(data, ttype, net, wal)
                linkified = f'<a href="{link}">{amt:,.6f} {symbol}</a>' if link else f"{amt:,.6f} {symbol}"
                msg = format_alert(target, item, symbol, amt, (prev or {}).get("amount") if prev else None, linkified)
                dest = target.get("dest", {})
                try:
                    await bot.send_message(chat_id=dest.get("chat_id"),
                                           message_thread_id=dest.get("topic_id"),
                                           text=msg, disable_web_page_preview=True)
                    logger.info("alert sent: %s %s %s -> %s", ttype, net, utils.mask_addr(wal), dest.get("chat_id"))
                except Exception as e:
                    logger.exception("telegram send error: %s", e)
            state[k] = upd if upd else {"amount": amt, "ts": int(time.time()), "last_alert_ts": (prev or {}).get("last_alert_ts",0)}
        except Exception as e:
            logger.exception("tick error: %s", e)

    for target in data.get("targets", []):
        if not target.get("enabled", True): continue
        for item in target.get("watch", []):
            jobs.append(asyncio.create_task(handle_one(target, item)))

    if jobs:
        await asyncio.gather(*jobs)
        storage.save_state(state)

async def monitor_loop(bot: Bot):
    while True:
        try:
            await poll_once_and_alert(bot)
        except Exception:
            logger.exception("monitor loop crash")
        interval = int(storage.get_data().get("polling",{}).get("interval_sec", 120))
        await asyncio.sleep(interval)

# ---------- run ----------
async def _amain():
    keys = storage.load_keys(HERE / "keys.json")
    storage.load_or_init_data(HERE / "data.json")
    storage.load_or_init_state(HERE / "state.json")

    bot = Bot(keys["telegram_bot_token"], default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()

    from bot import router as bot_router
    dp.include_router(bot_router)

    asyncio.create_task(monitor_loop(bot))
    await dp.start_polling(bot)

if __name__ == "__main__":
    if sys.platform.startswith("win"):
        try:
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        except Exception:
            pass
    asyncio.run(_amain())
