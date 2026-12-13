"""Queue gameplay messages with the state change that produced them."""
import logging
from secrets import token_urlsafe
from time import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, TelegramError
from telegram.error import RetryAfter, Unauthorized

import GamesController

logger = logging.getLogger(__name__)


class GameMessages:
    def __init__(self, game):
        self.game = game

    def send_message(self, uid, text, reply_markup=None):
        rows = []
        if reply_markup:
            # Only choices on this recipient's current keyboard are valid.
            choices = {}
            for row in reply_markup.inline_keyboard:
                buttons = []
                for button in row:
                    token = f"{self.game.cid}:{token_urlsafe(12)}"
                    choices[token] = button.callback_data
                    buttons.append([button.text, token])
                rows.append(buttons)
            self.game.prompts[uid] = choices
        self.game.outbox.append(dict(uid=uid, text=text, rows=rows))

    def edit_message_text(self, text, uid, message_id):
        self.game.outbox.append(dict(uid=uid, text=text, edit=message_id))


def _send(bot, item):
    uid, text = item["uid"], item["text"]
    if "edit" in item:
        try:
            bot.edit_message_text(text, uid, item["edit"])
            return
        except (TelegramError, OSError):
            # The original message might have been deleted. Preserve private results.
            logger.warning("Edit failed, sending a new message", exc_info=True)
    rows = item.get("rows")
    if rows:
        markup = InlineKeyboardMarkup([
            [InlineKeyboardButton(label, callback_data=token) for label, token in row]
            for row in rows
        ])
        bot.send_message(uid, text, reply_markup=markup)
    else:
        bot.send_message(uid, text)


def flush(bot, game, retry=False, recipient=None):
    GamesController.save()
    blocked = set()
    remaining = []
    notify = False
    for item in game.outbox:
        uid = item["uid"]
        if (recipient is not None and uid != recipient) or uid in blocked:
            remaining.append(item)
            continue
        if item.get("failed") and not retry and item.get("retry_at", float("inf")) > time():
            blocked.add(uid)
            remaining.append(item)
            continue
        try:
            _send(bot, item)
        except (TelegramError, OSError) as exc:
            logger.exception("Game message delivery failed in group %s", game.cid)
            notify |= uid != game.cid and not item.get("failed")
            item["failed"] = True
            item.pop("retry_at", None)
            attempts = item.get("attempts", 0) + 1
            item["attempts"] = attempts
            if attempts <= 3 and not isinstance(exc, Unauthorized):
                delay = exc.retry_after if isinstance(exc, RetryAfter) else 5 * attempts
                item["retry_at"] = time() + delay
            blocked.add(uid)
            remaining.append(item)
    game.outbox = remaining
    if game.finished and not any(item["uid"] == game.cid for item in remaining):
        GamesController.games.pop(game.cid, None)
    GamesController.save()
    if notify and not game.finished:
        try:
            bot.send_message(game.cid, "\u200Fارسال پیام خصوصی به یکی از بازیکنان ناموفق بود. "
                             "اگر پیامی دریافت نکرده‌اید، در گفت‌وگوی خصوصی با بات "
                             "دستور \u200E/resume\u200E را بفرستید.")
        except (TelegramError, OSError):
            logger.exception("Could not announce delivery failure")
