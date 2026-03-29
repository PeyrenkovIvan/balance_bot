
# -*- coding: utf-8 -*-
"""
tg_safe.py — безопасные обёртки для отправки/редактирования сообщений в Telegram.

Задача: убрать ошибку
  aiogram.exceptions.TelegramBadRequest: Bad Request: can't parse entities: Unsupported start tag
которая возникает из-за неподдерживаемых HTML‑тегов/неэкранированного текста.

Как работает:
- Пытаемся отправить/отредактировать сообщение с parse_mode="HTML"
- Если Telegram возвращает BadRequest по парсингу, автоматически
  экранируем весь текст и отправляем/редактируем БЕЗ parse_mode

=> Бот больше не падает на разметке, а сообщение всё равно уходит.
"""

from typing import Optional
from aiogram import Bot
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message
import html

ALLOWED_TAGS = {"b","strong","i","em","u","ins","s","strike","del","a","code","pre","tg-spoiler"}

def _looks_like_html(text: str) -> bool:
    return "<" in text and ">" in text

def soft_sanitize_html(text: str) -> str:
    """
    Мягкая "санитация": оставляем только разрешённые теги,
    остальные угловые скобки экранируем.
    Подходит для уже собранных шаблонов.
    """
    out = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "<":
            # попытаемся найти закрывающий ">" и проверить тег
            j = text.find(">", i+1)
            if j == -1:
                # нет закрытия — экранируем остаток
                out.append(html.escape(text[i:]))
                break
            tag_body = text[i+1:j].strip().lower().split()[0].strip("/")
            if tag_body in ALLOWED_TAGS or (tag_body and tag_body.startswith("a")):
                out.append(text[i:j+1])
            else:
                out.append(html.escape(text[i:j+1]))
            i = j + 1
        elif ch == "&":
            # оставим стандартные сущности; если левое — не трогаем
            out.append(ch)
            i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)

async def send_message_safe(bot: Bot, chat_id: int, text: str, **kwargs):
    """
    Сначала пробуем HTML, если Telegram ругается — шлём как plain‑text.
    """
    try:
        return await bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, **kwargs)
    except TelegramBadRequest as e:
        # повторим без HTML, но с экранированием — чтобы ВСЕГДА доставить
        safe = html.escape(text)
        return await bot.send_message(chat_id, safe, parse_mode=None, **kwargs)

async def edit_text_safe(message: Message, text: str, **kwargs):
    """
    Безопасная замена текста у существующего сообщения.
    """
    try:
        return await message.edit_text(text, parse_mode=ParseMode.HTML, **kwargs)
    except TelegramBadRequest:
        safe = html.escape(text)
        return await message.edit_text(safe, parse_mode=None, **kwargs)

async def edit_or_send_safe(bot: Bot, message: Message, text: str, **kwargs):
    """
    Иногда edit_text запрещён (например, слишком старое сообщение).
    Попробуем edit, если нельзя — отправим новое.
    """
    try:
        return await edit_text_safe(message, text, **kwargs)
    except TelegramBadRequest:
        return await send_message_safe(bot, message.chat.id, text, **kwargs)
