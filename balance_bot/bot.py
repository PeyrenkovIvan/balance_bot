# -*- coding: utf-8 -*-
import logging, re
from typing import Dict, Any
from aiogram import types, F, Router
from aiogram.filters import CommandStart, Command
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

import storage
import utils

logger = logging.getLogger("bot")
router = Router()

SUPPORTED_EVM = [
    "ethereum","arbitrum","optimism","base","bsc","polygon",
    "avalanche","fantom","gnosis","cronos","zksync","linea",
    "scroll","mantle","opbnb","kava","celo","moonbeam",
    "moonriver","aurora","telos","harmony"
]

# --- helpers ---
HEX42 = re.compile(r"^0x[a-fA-F0-9]{40}$")
def _is_evm_addr_ok(s: str) -> bool:
    s = (s or "").strip()
    try:
        return bool(HEX42.match(s)) or bool(utils.is_evm_addr(s))
    except Exception:
        return bool(HEX42.match(s))

def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def reply_main_menu():
    kb = ReplyKeyboardBuilder()
    kb.button(text="➕ Добавить")
    kb.button(text="📋 Список")
    kb.button(text="⚙️ Порог/Интервал")
    kb.adjust(3)
    return kb.as_markup(resize_keyboard=True)

def inline_add_menu():
    kb = InlineKeyboardBuilder()
    kb.button(text="EVM: нативный", callback_data="add_evm_native")
    kb.button(text="EVM: ERC-20",  callback_data="add_evm_token")
    kb.button(text="Solana: нативный", callback_data="add_sol_native")
    kb.button(text="Solana: SPL (mint)", callback_data="add_sol_spl")
    kb.adjust(1)
    return kb.as_markup()

def inline_targets_menu(chat_id: int, topic_id: int | None):
    items = storage.targets_for_chat(chat_id, topic_id)
    kb = InlineKeyboardBuilder()
    for t in items:
        kb.button(text=("⏸ Выкл" if t.get("enabled", True) else "▶️ Вкл"), callback_data=f"toggle_id::{t['id']}")
        kb.button(text="🗑 Удалить", callback_data=f"remove_id::{t['id']}")
    if items:
        kb.adjust(*([2] * len(items)))
    kb.button(text="⟳ Обновить", callback_data="refresh_list")
    kb.button(text="▶️ Вкл все", callback_data="enable_all_cb")
    kb.button(text="⏸ Выкл все", callback_data="disable_all_cb")
    kb.button(text="🗑 Удалить все", callback_data="delete_all_cb")
    kb.adjust(2,2)
    return kb.as_markup()

def register_handlers(dp):
    dp.include_router(router)

async def _render_list_text(chat_id: int, topic_id: int | None) -> str:
    items = storage.targets_for_chat(chat_id, topic_id)
    if not items:
        return "Список пуст. Нажми «➕ Добавить»."
    lines = ["<b>Список</b>"]
    for i, t in enumerate(items, 1):
        status = "🟢 Вкл" if t.get("enabled", True) else "⏸ Выкл"
        watch = ", ".join([(w.get("symbol") or w.get("kind") or w.get("mint","?")) for w in t.get("watch",[])])
        lines.append(f"<b>{i}.</b> <code>{t['type']}/{t['network']}</code>\n└ <code>{utils.mask_addr(t['wallet'])}</code>\n└ [{watch}] • {status}")
    lines.append("\n<b>Массово:</b>")
    lines.append("— /disable_all   — /enable_all   — /delete_all")
    return "\n".join(lines)

async def show_list(msg: types.Message):
    chat_id = msg.chat.id
    topic_id = getattr(msg, "message_thread_id", None)
    await msg.reply(await _render_list_text(chat_id, topic_id), reply_markup=inline_targets_menu(chat_id, topic_id))

async def show_settings(msg: types.Message):
    p = storage.get_data().get("polling", {})
    txt = (
        "⚙️ <b>Текущие настройки (общие)</b>\n"
        f"• interval_sec: <b>{p.get('interval_sec',120)}</b>\n"
        f"• min_abs_change: <b>{p.get('min_abs_change',0.001)}</b>\n"
        f"• min_pct_change: <b>{p.get('min_pct_change',0.1)}%</b>\n"
        f"• only_decrease: <b>{p.get('only_decrease',False)}</b>\n"
        f"• cooldown_sec: <b>{p.get('cooldown_sec',300)}</b>\n"
        f"• only_changed: <b>{p.get('only_changed',True)}</b>\n\n"
        "<b>Команды:</b>\n"
        f"{_esc('/set_interval 180')}\n"
        f"{_esc('/set_abs 0.005')}\n"
        f"{_esc('/set_pct 0.2')}\n"
        f"{_esc('/set_only_decrease on|off')}\n"
        f"{_esc('/set_cooldown 300')}\n"
        f"{_esc('/set_only_changed on|off')}\n"
        f"{_esc('/set_rpc <network> <url>')}\n"
        f"{_esc('/del_rpc <network>')}\n"
        f"{_esc('/force_tick')}"
    )
    await msg.reply(txt, reply_markup=reply_main_menu())

def _on_off_to_bool(s: str) -> bool:
    return (s or "").lower() in ["on","true","1","yes","y","да","+"]

# --- start / menu ---
@router.message(CommandStart())
async def start(m: types.Message):
    await m.reply(
        "Баланс-чекер. Добавляй кошельки/токены — буду слать дифф-алерты.\n"
        "Меню снизу или команды: /add /list /settings /force_tick",
        reply_markup=reply_main_menu()
    )

@router.message(F.text == "➕ Добавить")
async def click_add(m: types.Message):
    await cmd_add(m)

@router.message(F.text == "📋 Список")
async def click_list(m: types.Message):
    await show_list(m)

@router.message(F.text == "⚙️ Порог/Интервал")
async def click_settings(m: types.Message):
    await cmd_settings(m)

# --- commands ---
@router.message(Command("add"))
async def cmd_add(m: types.Message):
    await m.reply("Выбери тип:", reply_markup=inline_add_menu())

@router.message(Command("list"))
async def cmd_list(m: types.Message):
    await show_list(m)

@router.message(Command("settings"))
async def cmd_settings(m: types.Message):
    await show_settings(m)

@router.message(Command("force_tick"))
async def cmd_force_tick(m: types.Message):
    await m.reply("⏱ Фоновый монитор скоро пришлёт фиксации. Для ускорения можно временно уменьшить /set_interval.")

# --- settings change (без изменений по сути) ---
@router.message(Command("set_interval"))
async def set_interval(m: types.Message):
    try:
        sec = int(m.text.split(maxsplit=1)[1])
        storage.get_data()["polling"]["interval_sec"] = max(5, sec)
        storage.save_data()
        await m.reply(f"✅ interval_sec = {storage.get_data()['polling']['interval_sec']}")
    except:
        await m.reply(_esc("Пример: /set_interval 180"))

@router.message(Command("set_abs"))
async def set_abs(m: types.Message):
    try:
        val = float(m.text.split(maxsplit=1)[1])
        storage.get_data()["polling"]["min_abs_change"] = max(0.0, val)
        storage.save_data()
        await m.reply(f"✅ min_abs_change = {storage.get_data()['polling']['min_abs_change']}")
    except:
        await m.reply(_esc("Пример: /set_abs 0.005"))

@router.message(Command("set_pct"))
async def set_pct(m: types.Message):
    try:
        val = float(m.text.split(maxsplit=1)[1])
        storage.get_data()["polling"]["min_pct_change"] = max(0.0, val)
        storage.save_data()
        await m.reply(f"✅ min_pct_change = {storage.get_data()['polling']['min_pct_change']}%")
    except:
        await m.reply(_esc("Пример: /set_pct 0.2"))

@router.message(Command("set_only_decrease"))
async def set_only_decrease(m: types.Message):
    try:
        val = m.text.split(maxsplit=1)[1]
        storage.get_data()["polling"]["only_decrease"] = _on_off_to_bool(val)
        storage.save_data()
        await m.reply(f"✅ only_decrease = {storage.get_data()['polling']['only_decrease']}")
    except:
        await m.reply(_esc("Пример: /set_only_decrease on"))

@router.message(Command("set_cooldown"))
async def set_cooldown(m: types.Message):
    try:
        sec = int(m.text.split(maxsplit=1)[1])
        storage.get_data()["polling"]["cooldown_sec"] = max(0, sec)
        storage.save_data()
        await m.reply(f"✅ cooldown_sec = {storage.get_data()['polling']['cooldown_sec']}")
    except:
        await m.reply(_esc("Пример: /set_cooldown 300"))

@router.message(Command("set_only_changed"))
async def set_only_changed(m: types.Message):
    try:
        val = m.text.split(maxsplit=1)[1]
        storage.get_data()["polling"]["only_changed"] = _on_off_to_bool(val)
        storage.save_data()
        await m.reply(f"✅ only_changed = {storage.get_data()['polling']['only_changed']}")
    except:
        await m.reply(_esc("Пример: /set_only_changed on"))

# --- add flows (PENDING FSM) ---
PENDING: Dict[int, Dict[str,Any]] = {}

@router.callback_query(F.data == "add_evm_native")
async def cb_add_evm_native(cb: types.CallbackQuery):
    PENDING[cb.from_user.id] = {"flow":"add_evm_native"}
    kb = InlineKeyboardBuilder()
    for n in SUPPORTED_EVM:
        kb.button(text=n, callback_data=f"pick_evm_net::{n}::native")
    kb.adjust(3)
    await cb.message.edit_text("Выбери EVM сеть:", reply_markup=kb.as_markup())
    await cb.answer()

@router.callback_query(F.data == "add_evm_token")
async def cb_add_evm_token(cb: types.CallbackQuery):
    PENDING[cb.from_user.id] = {"flow":"add_evm_token"}
    kb = InlineKeyboardBuilder()
    for n in SUPPORTED_EVM:
        kb.button(text=n, callback_data=f"pick_evm_net::{n}::token")
    kb.adjust(3)
    await cb.message.edit_text("Выбери EVM сеть:", reply_markup=kb.as_markup())
    await cb.answer()

@router.callback_query(F.data.startswith("pick_evm_net::"))
async def cb_pick_evm_net(cb: types.CallbackQuery):
    _, net, kind = cb.data.split("::")
    PENDING[cb.from_user.id] = {"flow": f"add_evm_{kind}", "network": net}
    await cb.message.edit_text("Отправь EVM кошелёк (0x…):")
    await cb.answer()

# ВАЖНО: этот хендлер теперь строго для сообщения с КОШЕЛЬКОМ — только если wallet ещё не задан
@router.message(lambda m: (PENDING.get(m.from_user.id,{}).get("flow") in ["add_evm_native","add_evm_token"])
                          and ("network" in PENDING.get(m.from_user.id,{}))
                          and ("wallet" not in PENDING.get(m.from_user.id,{})))
async def msg_evm_wallet(m: types.Message):
    ctx = PENDING[m.from_user.id]
    txt = m.text.strip()
    if not _is_evm_addr_ok(txt):
        await m.reply("Неверный адрес (ожидается 0x... 42 символа).")
        return
    ctx["wallet"] = txt
    if ctx["flow"] == "add_evm_native":
        t = {
            "id": utils.new_id(),
            "type": "evm",
            "network": ctx["network"],
            "wallet": ctx["wallet"],
            "watch": [ {"kind":"native"} ],
            "dest": { "chat_id": m.chat.id, "topic_id": getattr(m, "message_thread_id", None) },
            "enabled": True
        }
        storage.add_target(t)
        await m.reply(f"✅ Добавлено: {t['network']} / <code>{utils.mask_addr(t['wallet'])}</code> (native)", reply_markup=reply_main_menu())
        PENDING.pop(m.from_user.id, None)
    else:
        await m.reply("Теперь пришли адрес контракта ERC-20 (0x…):")

# Этот хендлер для КОНТРАКТА — только если wallet уже есть, а token ещё нет
@router.message(lambda m: (PENDING.get(m.from_user.id,{}).get("flow") == "add_evm_token")
                          and ("wallet" in PENDING.get(m.from_user.id,{}))
                          and ("token" not in PENDING.get(m.from_user.id,{})))
async def msg_evm_token_contract(m: types.Message):
    ctx = PENDING[m.from_user.id]
    txt = m.text.strip()
    if not _is_evm_addr_ok(txt):
        await m.reply("Неверный адрес контракта (ожидается 0x... 42 символа).")
        return
    ctx["token"] = txt
    await m.reply("Ок. Пришли символ токена (например, USDT):")

@router.message(lambda m: (PENDING.get(m.from_user.id,{}).get("flow") == "add_evm_token")
                          and ("token" in PENDING.get(m.from_user.id,{})))
async def msg_evm_token_symbol(m: types.Message):
    ctx = PENDING[m.from_user.id]
    sym = (m.text or "").strip().upper()[:20]
    if not sym:
        await m.reply("Нужен SYMBOL, например USDT")
        return
    t = {
        "id": utils.new_id(),
        "type": "evm",
        "network": ctx["network"],
        "wallet": ctx["wallet"],
        "watch": [ {"kind":"erc20","address": ctx["token"], "symbol": sym} ],
        "dest": { "chat_id": m.chat.id, "topic_id": getattr(m, "message_thread_id", None) },
        "enabled": True
    }
    storage.add_target(t)
    await m.reply(f"✅ Добавлено: {t['network']} / <code>{utils.mask_addr(t['wallet'])}</code> / {sym}", reply_markup=reply_main_menu())
    PENDING.pop(m.from_user.id, None)

@router.message(lambda m: (PENDING.get(m.from_user.id,{}).get("flow") == "add_evm_token")
                          and ("symbol" in PENDING.get(m.from_user.id,{})))
async def msg_evm_token_decimals(m: types.Message):
    ctx = PENDING[m.from_user.id]
    try:
        dec = int((m.text or "").strip())
        if not (0 <= dec <= 36):
            raise ValueError
    except:
        await m.reply("Нужно целое число 0..36")
        return

    t = {
        "id": utils.new_id(),
        "type": "evm",
        "network": ctx["network"],
        "wallet": ctx["wallet"],
        "watch": [ {"kind":"erc20","address": ctx["token"], "symbol": ctx["symbol"], "decimals": dec} ],
        "dest": { "chat_id": m.chat.id, "topic_id": getattr(m, "message_thread_id", None) },
        "enabled": True
    }
    storage.add_target(t)
    await m.reply(f"✅ Добавлено: {t['network']} / <code>{utils.mask_addr(t['wallet'])}</code> / {ctx['symbol']}", reply_markup=reply_main_menu())
    PENDING.pop(m.from_user.id, None)

# --- Solana (как у тебя) ---
@router.callback_query(F.data == "add_sol_native")
async def cb_add_sol_native(cb: types.CallbackQuery):
    PENDING[cb.from_user.id] = {"flow":"add_sol_native"}
    await cb.message.edit_text("Пришли Solana pubkey:")
    await cb.answer()

@router.message(lambda m: PENDING.get(m.from_user.id,{}).get("flow") == "add_sol_native")
async def msg_sol_wallet(m: types.Message):
    ctx = PENDING[m.from_user.id]
    wal = (m.text or "").strip()
    if len(wal) < 32:
        await m.reply("Похоже, это не Solana pubkey.")
        return
    t = {
        "id": utils.new_id(),
        "type": "solana",
        "network": "sol",
        "wallet": wal,
        "watch": [ {"kind":"native"} ],
        "dest": { "chat_id": m.chat.id, "topic_id": getattr(m, "message_thread_id", None) },
        "enabled": True
    }
    storage.add_target(t)
    await m.reply(f"✅ Добавлено: sol / <code>{utils.mask_addr(wal)}</code> (native)", reply_markup=reply_main_menu())
    PENDING.pop(m.from_user.id, None)

@router.callback_query(F.data == "add_sol_spl")
async def cb_add_sol_spl(cb: types.CallbackQuery):
    PENDING[cb.from_user.id] = {"flow":"add_sol_spl"}
    await cb.message.edit_text("Пришли Solana pubkey (владельца):")
    await cb.answer()

@router.message(lambda m: PENDING.get(m.from_user.id,{}).get("flow") == "add_sol_spl")
async def msg_sol_spl_flow(m: types.Message):
    ctx = PENDING[m.from_user.id]
    if "wallet" not in ctx:
        wal = (m.text or "").strip()
        if len(wal) < 32:
            await m.reply("Похоже, это не Solana pubkey.")
            return
        ctx["wallet"] = wal
        await m.reply("Теперь пришли mint адрес SPL токена:")
        return
    if "mint" not in ctx:
        ctx["mint"] = (m.text or "").strip()
        await m.reply("Укажи SYMBOL этого SPL (например, USDC):")
        return
    if "symbol" not in ctx:
        sym = (m.text or "").strip().upper()[:20]
        if not sym:
            await m.reply("Нужен SYMBOL.")
            return
        t = {
            "id": utils.new_id(),
            "type": "solana",
            "network": "sol",
            "wallet": ctx["wallet"],
            "watch": [ {"kind":"spl","mint": ctx["mint"], "symbol": sym} ],
            "dest": { "chat_id": m.chat.id, "topic_id": getattr(m, "message_thread_id", None) },
            "enabled": True
        }
        storage.add_target(t)
        await m.reply(f"✅ Добавлено: sol / <code>{utils.mask_addr(ctx['wallet'])}</code> / SPL {sym}", reply_markup=reply_main_menu())
        PENDING.pop(m.from_user.id, None)
        return

# --- список / массовые действия ---
@router.callback_query(F.data == "refresh_list")
async def cb_refresh_list(cb: types.CallbackQuery):
    chat_id = cb.message.chat.id
    topic_id = getattr(cb.message, "message_thread_id", None)
    await cb.message.edit_text(await _render_list_text(chat_id, topic_id), reply_markup=inline_targets_menu(chat_id, topic_id))
    await cb.answer()

@router.callback_query(F.data.startswith("toggle_id::"))
async def cb_toggle_idx(cb: types.CallbackQuery):
    tid = cb.data.split("::",1)[1]
    items = storage.get_data().get("targets", [])
    cur = next((t for t in items if t.get("id")==tid), None)
    if not cur:
        await cb.answer("Не найдено", show_alert=True); return
    new_val = not cur.get("enabled", True)
    ok = storage.toggle_target_by_id(tid, new_val)
    await cb.answer("Ок" if ok else "Ошибка")
    chat_id = cb.message.chat.id
    topic_id = getattr(cb.message, "message_thread_id", None)
    await cb.message.edit_text(await _render_list_text(chat_id, topic_id), reply_markup=inline_targets_menu(chat_id, topic_id))

@router.callback_query(F.data.startswith("remove_id::"))
async def cb_remove_idx(cb: types.CallbackQuery):
    tid = cb.data.split("::",1)[1]
    ok = storage.remove_target_by_id(tid)
    await cb.answer("Удалено" if ok else "Не найдено")
    chat_id = cb.message.chat.id
    topic_id = getattr(cb.message, "message_thread_id", None)
    await cb.message.edit_text(await _render_list_text(chat_id, topic_id), reply_markup=inline_targets_menu(chat_id, topic_id))

@router.callback_query(F.data == "enable_all_cb")
async def cb_enable_all(cb: types.CallbackQuery):
    cnt = storage.set_enabled_for_chat(cb.message.chat.id, getattr(cb.message, "message_thread_id", None), True)
    await cb.answer(f"Включено: {cnt}")
    await cb.message.edit_text(await _render_list_text(cb.message.chat.id, getattr(cb.message, "message_thread_id", None)), reply_markup=inline_targets_menu(cb.message.chat.id, getattr(cb.message, "message_thread_id", None)))

@router.callback_query(F.data == "disable_all_cb")
async def cb_disable_all(cb: types.CallbackQuery):
    cnt = storage.set_enabled_for_chat(cb.message.chat.id, getattr(cb.message, "message_thread_id", None), False)
    await cb.answer(f"Выключено: {cnt}")
    await cb.message.edit_text(await _render_list_text(cb.message.chat.id, getattr(cb.message, "message_thread_id", None)), reply_markup=inline_targets_menu(cb.message.chat.id, getattr(cb.message, "message_thread_id", None)))

@router.callback_query(F.data == "delete_all_cb")
async def cb_delete_all(cb: types.CallbackQuery):
    cnt = storage.remove_all_for_chat(cb.message.chat.id, getattr(cb.message, "message_thread_id", None))
    await cb.answer(f"Удалено: {cnt}")
    await cb.message.edit_text(await _render_list_text(cb.message.chat.id, getattr(cb.message, "message_thread_id", None)), reply_markup=inline_targets_menu(cb.message.chat.id, getattr(cb.message, "message_thread_id", None)))
