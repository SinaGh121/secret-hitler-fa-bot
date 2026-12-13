import logging as log
import os
from pathlib import Path

import datetime
from html import escape
from GameMessages import GameMessages, flush



from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ParseMode, TelegramError


import MainController
import GamesController
from Constants.Config import load_stats, save_stats
from Boardgamebox.Board import Board
from Boardgamebox.Game import Game
from Boardgamebox.Player import Player, format_name
from Constants.Config import ADMIN

# Enable logging
LOG_DIR = Path(__file__).resolve().parent / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / "logging.log"

log.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
                level=log.INFO,
                filename=str(LOG_FILE))

logger = log.getLogger(__name__)

_BOT_USERNAME_CACHE = None

def _get_bot_ref(bot):
    global _BOT_USERNAME_CACHE
    if _BOT_USERNAME_CACHE:
        return _BOT_USERNAME_CACHE
    try:
        username = getattr(bot, "username", None)
        if not username:
            me = bot.getMe()
            username = getattr(me, "username", None)
        if username:
            _BOT_USERNAME_CACHE = "@" + username
            return _BOT_USERNAME_CACHE
    except (TelegramError, OSError):
        logger.exception("Could not resolve bot username")
    return ""

commands = [  # command description used in the "help" command
    '\u061C\u200E/help\u200E - فهرست دستورهای موجود را نمایش می‌دهد',
    '\u061C\u200E/start\u200E - توضیح کوتاهی دربارهٔ راز هیتلر ارائه می‌دهد',
    '\u061C\u200E/symbols\u200E - همهٔ نمادهای ممکنِ صفحه را نمایش می‌دهد',
    '\u061C\u200E/rules\u200E - پیوندی به قوانین رسمی راز هیتلر می‌دهد',
    '\u061C\u200E/newgame\u200E - یک بازی جدید ایجاد می‌کند',
    '\u061C\u200E/join\u200E - به یک بازی موجود می‌پیوندد',
    '\u061C\u200E/startgame\u200E - پس از پیوستن همهٔ بازیکنان، بازی را آغاز می‌کند',
    '\u061C\u200E/cancelgame\u200E - بازی موجود را لغو می‌کند؛ تمام داده‌های بازی از بین می‌رود',
    '\u061C\u200E/board\u200E - صفحهٔ فعلی را با سیاست‌های فاشیستی و لیبرالی، ترتیب ریاست‌جمهوری و شمارندهٔ انتخابات نشان می‌دهد',
    '\u061C\u200E/ping\u200E - وضعیت اتصال بات را بررسی می‌کند',
    '\u061C\u200E/version\u200E - نسخهٔ بات و شناسهٔ استقرار را نمایش می‌دهد',
    '\u061C\u200E/votes\u200E - پس از یک دقیقه نشان می‌دهد چه کسانی رأی داده‌اند',
    '\u061C\u200E/resume\u200E - پیام‌هایی را که به دستتان نرسیده‌اند دوباره می‌فرستد',
    '\u061C\u200E/calltovote\u200E - پس از یک دقیقه به کسانی که هنوز رأی نداده‌اند یادآوری می‌کند'
]


symbols = [  # board status symbols
    u'\u200F\u2B1C\uFE0F خانهٔ خالی بدون قدرت ویژه',
    u'\u200F\U0001F7E6 سیاست لیبرالی تصویب‌شده',
    u'\u200F\U0001F7E5 سیاست فاشیستی تصویب‌شده',
    u'\u200F\u2716\uFE0F انتخابات ناموفق یا وتوی پذیرفته‌شده',
    u'\u200F\U0001F52E قدرت ریاست‌جمهوری: بررسی سیاست‌ها',
    u'\u200F\U0001F50E قدرت ریاست‌جمهوری: بررسی وفاداری',
    u'\u200F\U0001F5E1 قدرت ریاست‌جمهوری: اعدام',
    u'\u200F\U0001F454 قدرت ریاست‌جمهوری: برگزاری انتخابات ویژه',
    u'\u200F\U0001F54A پیروزی لیبرال‌ها',
    u'\u200F\u2620 پیروزی فاشیست‌ها'
]


def command_symbols(bot, update):
    cid = update.message.chat_id
    symbol_text = '\u200Fنمادهای زیر ممکن است روی صفحه ظاهر شوند:\n'
    for i in symbols:
        symbol_text += i + '\n'
    bot.send_message(cid, symbol_text)


def command_board(bot, update):
    cid = update.message.chat_id
    if cid in GamesController.games.keys():
        if GamesController.games[cid].board:
            bot.send_message(cid, GamesController.games[cid].board.print_board())
        else:
            bot.send_message(
                cid,
                '\u200Fهیچ بازی در حال اجرا در این چت وجود ندارد. با \u200E/startgame\u200E بازی را آغاز کنید'
            )
    else:
        bot.send_message(
            cid,
            '\u200Fهیچ بازی‌ای در این چت وجود ندارد. با \u200E/newgame\u200E یک بازی جدید بسازید'
        )



def command_testboard(bot, update):
    cid = update.message.chat_id
    sample_names = [
        "Maryam", "Mohammad", "Anoosha", "Pooya", "Alireza.GH",
        "Pargol", "Shirin", "Solmaz", "Sina"
    ]
    game = Game(cid, update.message.from_user.id)
    uid_base = 1000
    for idx, name in enumerate(sample_names):
        player = Player(name, uid_base + idx)
        game.add_player(player.uid, player)
        game.player_sequence.append(player)
    board = Board(len(sample_names), game)
    board.state.liberal_track = 2
    board.state.fascist_track = 3
    board.state.failed_votes = 1
    if len(board.policies) > 14:
        board.policies = board.policies[:14]
    bot.send_message(cid, board.print_board())
def command_start(bot, update):
    cid = update.message.chat_id
    bot.send_message(
        cid,
        '\u200F«راز هیتلر» یک بازی گروهی با نقش‌های مخفی برای ۵ تا ۱۰ نفر است.\n'
        '\u200Fلیبرال‌ها در اکثریت‌اند، اما نمی‌دانند به چه کسی اعتماد کنند. آن‌ها باید با همکاری هم '
        '۵ سیاست لیبرالی تصویب کنند یا هیتلر را شناسایی و اعدام کنند.\n'
        '\u200Fفاشیست‌ها با تصویب ۶ سیاست فاشیستی پیروز می‌شوند. اگر پس از تصویب دست‌کم ۳ سیاست فاشیستی، '
        'هیتلر به‌عنوان صدراعظم انتخاب شود، فاشیست‌ها همان لحظه برنده می‌شوند!\n\n'
        '\u200Fمرا به یک گروه اضافه کنید و برای ساخت بازی \u200E/newgame\u200E را بنویسید!'
    )
    command_help(bot, update)


def command_rules(bot, update):
    cid = update.message.chat_id
    btn = [[InlineKeyboardButton('\u200Fقوانین', url="https://www.secrethitler.com/assets/Secret_Hitler_Rules.pdf")]]
    rulesMarkup = InlineKeyboardMarkup(btn)
    bot.send_message(cid, '\u200Fقوانین رسمی راز هیتلر را بخوانید:', reply_markup=rulesMarkup)


# version info
def _build_version_text():
    git_sha = os.getenv("GIT_SHA", "").strip()
    source_version = os.getenv("SOURCE_VERSION", "").strip()
    github_sha = os.getenv("GITHUB_SHA", "").strip()
    if not git_sha:
        git_sha = source_version or github_sha
    if git_sha:
        git_sha = git_sha[:7]
    return "‏نسخه: " + (git_sha if git_sha else "نامشخص")

def command_version(bot, update):
    cid = update.message.chat_id
    bot.send_message(cid, _build_version_text())


# pings the bot
def command_ping(bot, update):
    cid = update.message.chat_id
    bot.send_message(cid, 'pong')


# prints statistics, only ADMIN
def command_stats(bot, update):
    cid = update.message.chat_id
    if cid == ADMIN:
        stats = load_stats()
        stattext = (
            '\u200F+++ آمار +++\n'
            'پیروزی لیبرال‌ها (سیاست‌ها): ' + str(stats.get("libwin_policies")) + '\n'
            'پیروزی لیبرال‌ها (کشتن هیتلر): ' + str(stats.get("libwin_kill")) + '\n'
            'پیروزی فاشیست‌ها (سیاست‌ها): ' + str(stats.get("fascwin_policies")) + '\n'
            'پیروزی فاشیست‌ها (هیتلر به‌عنوان صدراعظم): ' + str(stats.get("fascwin_blue")) + '\n'
            'بازی‌های لغوشده: ' + str(stats.get("cancelled")) + '\n\n'
            'تعداد کل گروه‌ها: ' + str(len(stats.get("groups"))) + '\n'
            'بازی‌های در حال اجرا: ' + str(len(GamesController.games))
        )
        bot.send_message(cid, stattext)


# help page
def command_help(bot, update):
    cid = update.message.chat_id
    help_text = '\u200Fدستورهای زیر در دسترس هستند:\n'
    for i in commands:
        help_text += i + '\n'
    bot.send_message(cid, help_text)


def command_newgame(bot, update):
    cid = update.message.chat_id
    game = GamesController.games.get(cid, None)
    groupType = update.message.chat.type
    if groupType not in ['group', 'supergroup']:
        bot.send_message(
            cid,
            '\u200Fابتدا باید مرا به یک گروه اضافه کنید و سپس دستور \u200E/newgame\u200E را در همان گروه وارد کنید!'
        )
    elif game and game.finished:
        bot.send_message(cid, "\u200Fبرای دریافت نتیجهٔ بازی قبل، دستور \u200E/resume\u200E را در گروه بفرستید.")
    elif game:
        bot.send_message(
            cid,
            '\u200Fهم‌اکنون یک بازی در جریان است؛ برای پایان دادن به آن، دستور \u200E/cancelgame\u200E را وارد کنید!'
        )
    else:
        GamesController.games[cid] = Game(cid, update.message.from_user.id)
        GamesController.save()
        stats = load_stats()
        if cid not in stats.get("groups"):
            stats.get("groups").append(cid)
            save_stats(stats)
        bot.send_message(
            cid,
            '\u200Fبازی جدید ساخته شد! هر بازیکن باید با دستور \u200E/join\u200E به بازی بپیوندد.\n'
            'آغازگر بازی یا مدیر گروه هم برای شرکت در بازی باید از \u200E/join\u200E استفاده کند. پس از پیوستن همه، یکی از آن‌ها می‌تواند دستور '
            '\u200E/startgame\u200E را وارد کند!'
        )


def command_join(bot, update):
    groupName = update.message.chat.title
    cid = update.message.chat_id
    groupType = update.message.chat.type
    game = GamesController.games.get(cid, None)
    fname = update.message.from_user.first_name

    if groupType not in ['group', 'supergroup']:
        bot.send_message(
            cid,
            '\u200Fابتدا باید مرا به یک گروه اضافه کنید و سپس دستور \u200E/newgame\u200E را در همان گروه وارد کنید!'
        )
    elif not game:
        bot.send_message(
            cid,
            '\u200Fهیچ بازی‌ای در این چت وجود ندارد. با دستور \u200E/newgame\u200E یک بازی جدید بسازید.'
        )
    elif game.finished:
        flush(bot, game, retry=True)
    elif game.board:
        bot.send_message(
            cid,
            '\u200Fبازی آغاز شده است. لطفاً منتظر بازی بعدی بمانید!'
        )
    elif update.message.from_user.id in game.playerlist:
        bot.send_message(
            game.cid,
            '\u200Fشما قبلاً به بازی پیوسته‌اید، %s!' % format_name(fname)
        )
    elif len(game.playerlist) >= 10:
        bot.send_message(
            game.cid,
            '\u200Fبه حداکثر تعداد بازیکنان رسیده‌اید. لطفاً بازی را با دستور \u200E/startgame\u200E آغاز کنید!'
        )
    else:
        uid = update.message.from_user.id
        player = Player(fname, uid)
        try:
            bot.send_message(
                uid,
                '\u200Fشما به بازی در %s پیوستید. به‌زودی نقش مخفی شما را اعلام خواهم کرد.' % format_name(groupName)
            )
            game.add_player(uid, player)
        except (TelegramError, OSError):
            logger.exception("Could not send join confirmation")
            bot_ref = _get_bot_ref(bot)
            bot.send_message(
                game.cid,
                '\u200F%s، نمی‌توانم پیام خصوصی برایتان بفرستم. لطفاً به \u200E%s\u200E بروید و '
                'روی «\u200EStart\u200E» کلیک کنید.\nسپس باید دوباره دستور \u200E/join\u200E را ارسال کنید.' % (format_name(fname), bot_ref)
            )
        else:
            GamesController.save()
            fname = format_name(player.name)
            log.info("%s (%d) joined a game in %d" % (fname, uid, game.cid))
            if len(game.playerlist) > 4:
                bot.send_message(
                    game.cid,
                    '\u200F%s به بازی پیوست. اگر این آخرین بازیکن است و می‌خواهید بازی را با %d بازیکن آغاز کنید، '
                    'دستور \u200E/startgame\u200E را وارد کنید!' % (fname, len(game.playerlist))
                )
            else:
                bot.send_message(
                    game.cid,
                    '\u200F%s به بازی پیوست. تعداد بازیکنان فعلی: %d نفر. برای شروع بازی به ۵ تا ۱۰ بازیکن نیاز دارید.'
                    % (fname, len(game.playerlist))
                )


def command_startgame(bot, update):
    log.info('command_startgame called')
    cid = update.message.chat_id
    game = GamesController.games.get(cid, None)
    if not game:
        bot.send_message(
            cid,
            '\u200Fهیچ بازی‌ای در این چت وجود ندارد. با دستور \u200E/newgame\u200E یک بازی جدید بسازید'
        )
    elif game.finished:
        flush(bot, game, retry=True)
    elif game.board:
        bot.send_message(
            cid,
            '\u200Fبازی هم‌اکنون در حال اجرا است!'
        )
    elif update.message.from_user.id != game.initiator and bot.getChatMember(cid, update.message.from_user.id).status not in ("administrator", "creator"):
        bot.send_message(
            game.cid,
            '\u200Fفقط آغازگر بازی یا مدیر گروه می‌تواند با دستور \u200E/startgame\u200E بازی را آغاز کند'
        )
    elif len(game.playerlist) < 5:
        bot.send_message(
            game.cid,
            '\u200Fتعداد بازیکنان کافی نیست (حداقل ۵، حداکثر ۱۰). با دستور \u200E/join\u200E به بازی بپیوندید'
        )
    else:
        player_number = len(game.playerlist)
        messages = GameMessages(game)
        MainController.inform_players(messages, game, game.cid, player_number)
        MainController.inform_fascists(messages, game, player_number)
        game.board = Board(player_number, game)
        log.info(game.board)
        log.info("len(games) Command_startgame: " + str(len(GamesController.games)))
        game.shuffle_player_sequence()
        game.board.state.player_counter = 0
        messages.send_message(game.cid, game.board.print_board())
        MainController.start_round(messages, game)
        flush(bot, game)


def command_cancelgame(bot, update):
    log.info('command_cancelgame called')
    cid = update.message.chat_id
    if cid in GamesController.games.keys():
        game = GamesController.games[cid]
        uid = update.message.from_user.id
        if game.finished:
            flush(bot, game, retry=True)
        elif uid == game.initiator or bot.getChatMember(cid, uid).status in ("administrator", "creator"):
            game.outbox.clear()
            MainController.end_game(GameMessages(game), game, 99)
            flush(bot, game)
        else:
            bot.send_message(
                cid,
                '\u200Fفقط آغازگر بازی یا مدیر گروه می‌تواند با دستور \u200E/cancelgame\u200E بازی را لغو کند'
            )
    else:
        bot.send_message(
            cid,
            '\u200Fهیچ بازی‌ای در این چت وجود ندارد. با دستور \u200E/newgame\u200E یک بازی جدید بسازید'
        )


def command_resume(bot, update):
    cid = update.message.chat_id
    private = update.message.chat.type == "private"
    games = [game for game in GamesController.games.values()
             if (private or game.cid == cid) and any(item["uid"] == cid for item in game.outbox)]
    if not games:
        bot.send_message(cid, "\u200Fپیام ارسال‌نشده‌ای برای شما وجود ندارد.")
        return
    for game in games:
        flush(bot, game, retry=True, recipient=cid)
        if any(item["uid"] == cid for item in game.outbox):
            logger.warning("Messages still pending for chat %s", cid)


def _active_vote(bot, cid):
    game = GamesController.games.get(cid)
    if not game:
        bot.send_message(cid, "\u200Fبازی‌ای در این گروه وجود ندارد. با دستور \u200E/newgame\u200E یک بازی بسازید.")
    elif not game.dateinitvote:
        bot.send_message(cid, "\u200Fدر حال حاضر رأی‌گیری در جریان نیست.")
    elif datetime.datetime.now() - game.dateinitvote < datetime.timedelta(minutes=1):
        bot.send_message(cid, "\u200Fلطفاً یک دقیقه پس از شروع رأی‌گیری دوباره تلاش کنید.")
    else:
        return game


def command_votes(bot, update):
    game = _active_vote(bot, update.message.chat_id)
    if not game:
        return
    state = game.board.state
    lines = ["\u200Fوضعیت رأی‌گیری برای ریاست‌جمهوری %s و صدراعظمی %s:\n" % (
        format_name(state.nominated_president.name),
        format_name(state.nominated_chancellor.name))]
    for player in game.player_sequence:
        status = "رأی داده است." if player.uid in state.last_votes else "هنوز رأی نداده است."
        lines.append("\u200F%s %s" % (format_name(player.name), status))
    bot.send_message(game.cid, "\n".join(lines))


def command_calltovote(bot, update):
    game = _active_vote(bot, update.message.chat_id)
    if not game:
        return
    lines = [
        '\u200F<a href="tg://user?id=%d">%s</a>، لطفاً رأی خود را ثبت کنید.' %
        (p.uid, escape(format_name(p.name)))
        for p in game.player_sequence if p.uid not in game.board.state.last_votes
    ]
    if lines:
        bot.send_message(game.cid, text="\n".join(lines), parse_mode=ParseMode.HTML)
