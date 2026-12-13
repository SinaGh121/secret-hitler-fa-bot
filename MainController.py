#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Fork of Secret-Blue (https://github.com/d0tcc/Secret-Blue)
Original author : Julian Schrittwieser
Fork maintainer : Sina Ghaderi
License         : CC BY-NC-SA 4.0 – see LICENSE file
"""
__author__ = "Julian Schrittwieser (original), Sina Ghaderi (fork)"
__maintainer__ = "Sina Ghaderi"

import logging as log
import random
from random import randrange
from time import time
from GameMessages import GameMessages, flush

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, TelegramError
from telegram.ext import (Updater, CommandHandler, CallbackQueryHandler, TypeHandler)

import Commands
from Constants.Cards import (
    ACTION_CHOOSE,
    ACTION_INSPECT,
    ACTION_KILL,
    ACTION_POLICY,
    PARTY_FASCIST,
    PARTY_LIBERAL,
    POLICY_FASCIST,
    POLICY_LIBERAL,
    ROLE_FASCIST,
    ROLE_HITLER,
    ROLE_LIBERAL,
    playerSets,
)
from Constants.Config import TOKEN, load_stats, save_stats
from Boardgamebox.Game import Game
from Boardgamebox.Player import Player, format_name
import GamesController

import datetime

# Enable logging
log.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
                level=log.INFO,
                # filename='../logs/logging.log'
                )

logger = log.getLogger(__name__)

VOTE_LABELS = {
    "Ja": "\u0622\u0631\u06cc",
    "Nein": "\u0646\u0647",
}

VOTE_LINE_TEMPLATE = "\u200F%s رأی %s داد.\n"


def _vote_label(answer):
    return VOTE_LABELS.get(answer, answer)


def _format_vote_line(name, answer):
    return VOTE_LINE_TEMPLATE % (format_name(name), "موافق" if answer == "Ja" else "مخالف")


def initialize_testdata():
    # Sample game for quicker tests
    testgame = Game(-1001113216265, 15771023)
    GamesController.games[-1001113216265] = testgame
    players = [Player("سینا", 320853702), Player("Gustav", 305333239), Player("شیرین", 318940765), Player("Susi", 290308460), Player("Renate", 312027975)]
    for player in players:
        testgame.add_player(player.uid, player)


##
#
# Beginning of round
#
##
def start_round(bot, game):
    log.info('start_round called')
    if game.board.state.chosen_president is None:
        game.board.state.nominated_president = game.player_sequence[game.board.state.player_counter]
    else:
        game.board.state.nominated_president = game.board.state.chosen_president
        game.board.state.chosen_president = None
    pres_name = format_name(game.board.state.nominated_president.name)
    bot.send_message(
    game.cid,
    "\u200Fنامزد بعدی ریاست‌جمهوری %s است.\n%s، لطفاً در گفت‌وگوی خصوصی یک نامزد برای صدراعظمی معرفی کنید!" %
    (pres_name, pres_name)
)
    choose_chancellor(bot, game)
    # --> nominate_chosen_chancellor --> vote --> handle_voting --> count_votes --> voting_aftermath --> draw_policies
    # --> choose_policy --> pass_two_policies --> choose_policy --> enact_policy --> start_round


def choose_chancellor(bot, game):
    log.info('choose_chancellor called')
    strcid = str(game.cid)
    pres_uid = 0
    chan_uid = 0
    btns = []
    if game.board.state.president is not None:
        pres_uid = game.board.state.president.uid
    if game.board.state.chancellor is not None:
        chan_uid = game.board.state.chancellor.uid
    for uid in game.playerlist:
        # If there are only five players left in the
        # game, only the last elected Chancellor is
        # ineligible to be Chancellor Candidate; the
        # last President may be nominated.
        if len(game.player_sequence) > 5:
            if uid != game.board.state.nominated_president.uid and game.playerlist[
                uid].is_dead == False and uid != pres_uid and uid != chan_uid:
                name = game.playerlist[uid].name
                btns.append([InlineKeyboardButton(name, callback_data=strcid + "_chan_" + str(uid))])
        else:
            if uid != game.board.state.nominated_president.uid and game.playerlist[
                uid].is_dead == False and uid != chan_uid:
                name = game.playerlist[uid].name
                btns.append([InlineKeyboardButton(name, callback_data=strcid + "_chan_" + str(uid))])

    chancellorMarkup = InlineKeyboardMarkup(btns)
    bot.send_message(game.board.state.nominated_president.uid, game.board.print_board())
    bot.send_message(
    game.board.state.nominated_president.uid,
    '\u200Fلطفاً نامزد خود را برای صدراعظمی معرفی کنید!',
    reply_markup=chancellorMarkup
)



def nominate_chosen_chancellor(bot, game, callback, answer):
    game.board.state.nominated_chancellor = game.playerlist[answer]
    pres_name = format_name(game.board.state.nominated_president.name)
    chan_name = format_name(game.board.state.nominated_chancellor.name)
    log.info("President %s (%d) nominated %s (%d)" % (
        game.board.state.nominated_president.name, game.board.state.nominated_president.uid,
        game.board.state.nominated_chancellor.name, game.board.state.nominated_chancellor.uid))
    bot.edit_message_text(
        '\u200Fشما %s را به‌عنوان صدراعظم نامزد کردید!' %
        chan_name,
        callback.from_user.id,
        callback.message.message_id
    )
    bot.send_message(
        game.cid,
        '\u200F%s برای صدراعظمی، %s را معرفی کرد. لطفاً رأی دهید!' %
        (pres_name, chan_name)
    )
    vote(bot, game)


def vote(bot, game):
    log.info('vote called')
    # When voting starts we start the counter to see later with the vote/calltovote command we can see who voted.
    game.dateinitvote = datetime.datetime.now()
    strcid = str(game.cid)
    btns = [[InlineKeyboardButton(VOTE_LABELS["Ja"], callback_data=strcid + "_Ja"),
             InlineKeyboardButton(VOTE_LABELS["Nein"], callback_data=strcid + "_Nein")]]
    voteMarkup = InlineKeyboardMarkup(btns)
    pres_name = format_name(game.board.state.nominated_president.name)
    chan_name = format_name(game.board.state.nominated_chancellor.name)
    for uid in game.playerlist:
        if not game.playerlist[uid].is_dead:
            if game.playerlist[uid] is not game.board.state.nominated_president:
                # the nominated president already got the board before nominating a chancellor
                bot.send_message(uid, game.board.print_board())
            bot.send_message(
                uid,
                '\u200Fآیا می‌خواهید %s را به‌عنوان رئیس‌جمهور و %s را به‌عنوان صدراعظم انتخاب کنید؟' % (
                    pres_name,
                    chan_name
                ),
                reply_markup=voteMarkup
            )


def handle_voting(bot, game, callback, answer):
    uid = callback.from_user.id
    answer_text = _vote_label(answer)
    pres_name = format_name(game.board.state.nominated_president.name)
    chan_name = format_name(game.board.state.nominated_chancellor.name)
    bot.edit_message_text(
        '\u200Fرأی شما «%s» برای ریاست‌جمهوری %s و صدراعظمی %s ثبت شد.' %
        (answer_text, pres_name, chan_name),
        uid,
        callback.message.message_id
    )
    if uid not in game.board.state.last_votes:
        game.board.state.last_votes[uid] = answer
    if len(game.board.state.last_votes) == len(game.player_sequence):
        count_votes(bot, game)


def count_votes(bot, game):
    log.info('count_votes called')
    # Voted Ended
    game.dateinitvote = None
    voting_text = ""
    voting_success = False
    for player in game.player_sequence:
        if game.board.state.last_votes[player.uid] == "Ja":
            voting_text += _format_vote_line(game.playerlist[player.uid].name, "Ja")
        elif game.board.state.last_votes[player.uid] == "Nein":
            voting_text += _format_vote_line(game.playerlist[player.uid].name, "Nein")
    pres_name = format_name(game.board.state.nominated_president.name)
    chan_name = format_name(game.board.state.nominated_chancellor.name)
    if list(game.board.state.last_votes.values()).count("Ja") > (
        len(game.player_sequence) / 2):  # because player_sequence doesnt include dead
        # VOTING WAS SUCCESSFUL
        log.info("Voting successful")
        voting_text += "\u200Fدرود بر رئیس‌جمهور %s! درود بر صدراعظم %s!" % (
            pres_name, chan_name
        )
        game.board.state.chancellor = game.board.state.nominated_chancellor
        game.board.state.president = game.board.state.nominated_president
        game.board.state.nominated_president = None
        game.board.state.nominated_chancellor = None
        voting_success = True
        bot.send_message(game.cid, voting_text)
        voting_aftermath(bot, game, voting_success)
    else:
        log.info("Voting failed")
        voting_text += '\u200Fدولت پیشنهادی رأی اعتماد نگرفت!'
        game.board.state.nominated_president = None
        game.board.state.nominated_chancellor = None
        game.board.state.failed_votes += 1
        bot.send_message(game.cid, voting_text)
        if game.board.state.failed_votes == 3:
            do_anarchy(bot, game)
        else:
            voting_aftermath(bot, game, voting_success)


def voting_aftermath(bot, game, voting_success):
    log.info('voting_aftermath called')
    game.board.state.last_votes = {}
    if voting_success:
        if game.board.state.fascist_track >= 3 and game.board.state.chancellor.role == ROLE_HITLER:
            # fascists win, because Hitler was elected as chancellor after 3 fascist policies
            game.board.state.game_endcode = -2
            end_game(bot, game, game.board.state.game_endcode)
        elif game.board.state.fascist_track >= 3 and game.board.state.chancellor.role != ROLE_HITLER and game.board.state.chancellor not in game.board.state.not_blues:
            game.board.state.not_blues.append(game.board.state.chancellor)
            draw_policies(bot, game)
        else:
            # voting was successful and Hitler was not nominated as chancellor after 3 fascist policies
            draw_policies(bot, game)
    else:
        bot.send_message(game.cid, game.board.print_board())
        start_next_round(bot, game)


def draw_policies(bot, game):
    log.info('draw_policies called')
    strcid = str(game.cid)
    game.board.state.veto_refused = False
    # shuffle discard pile with rest if rest < 3
    shuffle_policy_pile(bot, game)
    btns = []
    for i in range(3):
        game.board.state.drawn_policies.append(game.board.policies.pop(0))
    for policy in game.board.state.drawn_policies:
        btns.append([InlineKeyboardButton(policy, callback_data=strcid + "_" + policy)])

    choosePolicyMarkup = InlineKeyboardMarkup(btns)
    bot.send_message(
        game.board.state.president.uid,
        '\u200Fشما ۳ کارت سیاست کشیدید. کدام‌یک را می‌خواهید کنار بگذارید؟',
        reply_markup=choosePolicyMarkup
    )


def choose_policy(bot, game, callback, answer):
    strcid = str(game.cid)
    uid = callback.from_user.id
    if len(game.board.state.drawn_policies) == 3:
        bot.edit_message_text(
            '\u200Fکارت «%s» را کنار گذاشتید.' % answer,
            uid,
            callback.message.message_id
        )
        # remove policy from drawn cards and add to discard pile, pass the other two policies
        for i in range(3):
            if game.board.state.drawn_policies[i] == answer:
                game.board.discards.append(game.board.state.drawn_policies.pop(i))
                break
        pass_two_policies(bot, game)
    elif len(game.board.state.drawn_policies) == 2:
        if answer == "veto":
            log.info("Player %s (%d) suggested a veto" % (callback.from_user.first_name, uid))
            bot.edit_message_text(
                '\u200Fپیشنهاد وتو را برای رئیس‌جمهور %s فرستادید.' %
                format_name(game.board.state.president.name),
                uid,
                callback.message.message_id
            )
            bot.send_message(
                game.cid,
                '\u200Fصدراعظم %s از رئیس‌جمهور %s خواست هر دو کارت را وتو کند.' % (
                    format_name(game.board.state.chancellor.name), format_name(game.board.state.president.name))
            )

            btns = [[InlineKeyboardButton('\u200Fپذیرش وتو', callback_data=strcid + "_yesveto")],
                    [InlineKeyboardButton('\u200Fرد وتو', callback_data=strcid + "_noveto")]]

            vetoMarkup = InlineKeyboardMarkup(btns)
            bot.send_message(
                game.board.state.president.uid,
                '\u200Fصدراعظم %s پیشنهاد وتو داده است. آیا موافقید '
                'هر دو کارت کنار گذاشته شوند؟' % format_name(game.board.state.chancellor.name),
                reply_markup=vetoMarkup
            )
        else:
            bot.edit_message_text(
                '\u200Fکارت «%s» را برای تصویب انتخاب کردید.' % answer,
                uid,
                callback.message.message_id
            )
            # remove policy from drawn cards and enact, discard the other card
            for i in range(2):
                if game.board.state.drawn_policies[i] == answer:
                    game.board.state.drawn_policies.pop(i)
                    break
            game.board.discards.append(game.board.state.drawn_policies.pop(0))
            assert len(game.board.state.drawn_policies) == 0
            enact_policy(bot, game, answer, False)
    else:
        log.error("choose_policy: drawn_policies should be 3 or 2, but was " + str(
            len(game.board.state.drawn_policies)))


def pass_two_policies(bot, game):
    log.info('pass_two_policies called')
    strcid = str(game.cid)
    btns = []
    for policy in game.board.state.drawn_policies:
        btns.append([InlineKeyboardButton(policy, callback_data=strcid + "_" + policy)])
    if game.board.state.fascist_track == 5 and not game.board.state.veto_refused:
        btns.append([InlineKeyboardButton('\u200Fوتو', callback_data=strcid + "_veto")])
        choosePolicyMarkup = InlineKeyboardMarkup(btns)
        bot.send_message(
            game.cid,
            '\u200Fرئیس‌جمهور %s دو کارت سیاست به صدراعظم %s داد.' % (
                format_name(game.board.state.president.name), format_name(game.board.state.chancellor.name)
            )
        )
        bot.send_message(
            game.board.state.chancellor.uid,
            '\u200Fرئیس‌جمهور %s دو کارت سیاست به شما داد. کدام سیاست را تصویب می‌کنید؟ همچنین می‌توانید از قدرت وتو استفاده کنید.' %
            format_name(game.board.state.president.name),
            reply_markup=choosePolicyMarkup
        )

    elif game.board.state.veto_refused:
        choosePolicyMarkup = InlineKeyboardMarkup(btns)
        bot.send_message(
            game.board.state.chancellor.uid,
            '\u200Fرئیس‌جمهور %s پیشنهاد وتوی شما را رد کرد. اکنون باید انتخاب کنید؛ کدام سیاست را تصویب می‌کنید؟' %
            format_name(game.board.state.president.name),
            reply_markup=choosePolicyMarkup
        )

    elif game.board.state.fascist_track < 5:
        choosePolicyMarkup = InlineKeyboardMarkup(btns)
        bot.send_message(
            game.board.state.chancellor.uid,
            '\u200Fرئیس‌جمهور %s دو کارت سیاست به شما داد. کدام سیاست را تصویب می‌کنید؟' %
            format_name(game.board.state.president.name),
            reply_markup=choosePolicyMarkup
        )


def enact_policy(bot, game, policy, anarchy):
    log.info('enact_policy called')
    if policy == POLICY_LIBERAL:
        game.board.state.liberal_track += 1
    elif policy == POLICY_FASCIST:
        game.board.state.fascist_track += 1
    label = "لیبرالی" if policy == POLICY_LIBERAL else "فاشیستی"
    game.board.state.failed_votes = 0  # reset counter
    if not anarchy:
        bot.send_message(
            game.cid,
            '\u200Fرئیس‌جمهور %s و صدراعظم %s یک سیاست %s تصویب کردند!' %
            (format_name(game.board.state.president.name), format_name(game.board.state.chancellor.name), label)
        )
    else:
        bot.send_message(
            game.cid,
            '\u200Fاولین کارت دسته به‌طور خودکار تصویب شد: %s' % label
        )
    if game.board.state.liberal_track < 5 and game.board.state.fascist_track < 6:
        game.pending_step = [time() + 3, "board", policy, anarchy]
        return
    bot.send_message(game.cid, game.board.print_board())
    # end of round
    game.board.state.game_endcode = 1 if game.board.state.liberal_track == 5 else -1
    end_game(bot, game, game.board.state.game_endcode)


def after_policy(bot, game, policy, anarchy):
    shuffle_policy_pile(bot, game)
    if not anarchy:
        if policy == POLICY_FASCIST:
            action = game.board.fascist_track_actions[game.board.state.fascist_track - 1]
            if action is None:
                start_next_round(bot, game)
            elif action == ACTION_POLICY:
                bot.send_message(
                    game.cid,
                    "\u200Fقدرت ریاست‌جمهوری فعال شد: بررسی سیاست‌ها " + u"\U0001F52E" +
                    "\n\u200Fرئیس‌جمهور %s اکنون از سه کارت سیاست بعدی در دسته باخبر است. "
                    "رئیس‌جمهور می‌تواند نتیجه را به دیگران بگوید "
                    "یا دربارهٔ آن دروغ بگوید!" % format_name(game.board.state.president.name)
                )
                action_policy(bot, game)
            elif action == ACTION_KILL:
                bot.send_message(
                    game.cid,
                    "\u200Fقدرت ریاست‌جمهوری فعال شد: اعدام " + u"\U0001F5E1" +
                    "\n\u200Fرئیس‌جمهور %s باید یک نفر را حذف کند. می‌توانید اکنون دربارهٔ این تصمیم "
                    "بحث کنید ولی رأی نهایی با رئیس‌جمهور است." % format_name(game.board.state.president.name)
                )
                action_kill(bot, game)
            elif action == ACTION_INSPECT:
                bot.send_message(
                    game.cid,
                    "\u200Fقدرت ریاست‌جمهوری فعال شد: بررسی وفاداری " + u"\U0001F50E" +
                    "\n\u200Fرئیس‌جمهور %s باید عضویت حزبی یکی از بازیکنان را بررسی کند. "
                    "رئیس‌جمهور می‌تواند نتیجه را به دیگران بگوید "
                    "یا دربارهٔ آن دروغ بگوید!" % format_name(game.board.state.president.name)
                )
                action_inspect(bot, game)
            elif action == ACTION_CHOOSE:
                bot.send_message(
                    game.cid,
                    "\u200Fقدرت ریاست‌جمهوری فعال شد: برگزاری انتخابات ویژه " + u"\U0001F454" +
                    "\n\u200Fرئیس‌جمهور %s باید نامزد بعدی ریاست‌جمهوری را انتخاب کند. سپس ترتیب نوبت "
                    "به حالت عادی بازمی‌گردد." % format_name(game.board.state.president.name)
                )

                action_choose(bot, game)
        else:
            start_next_round(bot, game)
    else:
        start_next_round(bot, game)


def choose_veto(bot, game, callback, answer):
    uid = callback.from_user.id
    if answer == "yesveto":
        log.info("Player %s (%d) accepted the veto" % (callback.from_user.first_name, uid))
        bot.edit_message_text(
            '\u200Fشما وتو را پذیرفتید!',
            uid,
            callback.message.message_id
        )

        bot.send_message(
            game.cid,
            '\u200Fرئیس‌جمهور %s پیشنهاد وتوی صدراعظم %s را پذیرفت. هیچ سیاستی تصویب نشد و شمارندهٔ انتخابات یک خانه جلو رفت.' %
            (format_name(game.board.state.president.name), format_name(game.board.state.chancellor.name))
        )
        game.board.discards += game.board.state.drawn_policies
        game.board.state.drawn_policies = []
        game.board.state.failed_votes += 1
        shuffle_policy_pile(bot, game)
        if game.board.state.failed_votes == 3:
            do_anarchy(bot, game)
        else:
            bot.send_message(game.cid, game.board.print_board())
            start_next_round(bot, game)
    elif answer == "noveto":
        log.info("Player %s (%d) declined the veto" % (callback.from_user.first_name, uid))
        game.board.state.veto_refused = True
        bot.edit_message_text(
            '\u200Fشما وتو را رد کردید!',
            uid,
            callback.message.message_id
        )
        bot.send_message(
            game.cid,
            '\u200Fرئیس‌جمهور %s پیشنهاد وتوی صدراعظم %s را رد کرد. اکنون صدراعظم باید یک سیاست را انتخاب کند!' % (
                format_name(game.board.state.president.name), format_name(game.board.state.chancellor.name)
            )
        )
        pass_two_policies(bot, game)
    else:
        log.error("choose_veto: Callback data can either be \"veto\" or \"noveto\", but not %s" % answer)


def do_anarchy(bot, game):
    log.info('do_anarchy called')
    bot.send_message(game.cid, game.board.print_board())
    bot.send_message(game.cid, '\u200Fهرج‌ومرج! شمارندهٔ انتخابات به خانهٔ سوم رسید.')
    game.board.state.president = None
    game.board.state.chancellor = None
    top_policy = game.board.policies.pop(0)
    game.board.state.last_votes = {}
    enact_policy(bot, game, top_policy, True)


def action_policy(bot, game):
    log.info('action_policy called')
    topPolicies = ""
    # shuffle discard pile with rest if rest < 3
    shuffle_policy_pile(bot, game)
    for i in range(3):
        topPolicies += game.board.policies[i] + "\n"
    bot.send_message(
        game.board.state.president.uid,
        '\u200Fسه کارت اول دستهٔ سیاست‌ها (از بالا به پایین):\n%s\nمی‌توانید دربارهٔ این موضوع دروغ بگویید.' %
        topPolicies
    )
    start_next_round(bot, game)


def action_kill(bot, game):
    log.info('action_kill called')
    strcid = str(game.cid)
    btns = []
    for uid in game.playerlist:
        if uid != game.board.state.president.uid and game.playerlist[uid].is_dead == False:
            name = game.playerlist[uid].name
            btns.append([InlineKeyboardButton(name, callback_data=strcid + "_kill_" + str(uid))])

    killMarkup = InlineKeyboardMarkup(btns)
    bot.send_message(game.board.state.president.uid, game.board.print_board())
    bot.send_message(
        game.board.state.president.uid,
        '\u200Fشما باید یک نفر را حذف کنید. می‌توانید دربارهٔ تصمیم خود با دیگران بحث کنید. عاقلانه انتخاب کنید!',
        reply_markup=killMarkup
    )


def choose_kill(bot, game, callback, answer):
    chosen = game.playerlist[answer]
    chosen.is_dead = True
    if game.player_sequence.index(chosen) <= game.board.state.player_counter:
        game.board.state.player_counter -= 1
    game.player_sequence.remove(chosen)
    game.board.state.dead += 1
    log.info("Player %s (%d) killed %s (%d)" % (
        callback.from_user.first_name, callback.from_user.id, format_name(chosen.name), chosen.uid))
    bot.edit_message_text(
        '\u200Fشما \u200E%s\u200E را کشتید!' % chosen.name,
        callback.from_user.id,
        callback.message.message_id
    )
    if chosen.role == ROLE_HITLER:
        bot.send_message(
            game.cid,
            '\u200Fرئیس‌جمهور ' + format_name(game.board.state.president.name) + '، ' + format_name(chosen.name) + ' را کشت.'
        )
        end_game(bot, game, 2)
    else:
        bot.send_message(
            game.cid,
            '\u200Fرئیس‌جمهور %s، %s را کشت؛ او هیتلر نبود. %s، شما از بازی حذف شدید و دیگر نمی‌توانید صحبت کنید یا رأی بدهید.' %
            (format_name(game.board.state.president.name), format_name(chosen.name), format_name(chosen.name))
        )
        bot.send_message(game.cid, game.board.print_board())
        start_next_round(bot, game)


def action_choose(bot, game):
    log.info('action_choose called')
    strcid = str(game.cid)
    btns = []

    for uid in game.playerlist:
        if uid != game.board.state.president.uid and game.playerlist[uid].is_dead == False:
            name = game.playerlist[uid].name
            btns.append([InlineKeyboardButton(name, callback_data=strcid + "_choo_" + str(uid))])

    inspectMarkup = InlineKeyboardMarkup(btns)
    bot.send_message(game.board.state.president.uid, game.board.print_board())
    bot.send_message(
        game.board.state.president.uid,
        '\u200Fشما باید نامزد بعدی ریاست‌جمهوری را انتخاب کنید. سپس ترتیب نوبت به حالت عادی بازمی‌گردد. عاقلانه انتخاب کنید!',
        reply_markup=inspectMarkup
    )


def choose_choose(bot, game, callback, answer):
    chosen = game.playerlist[answer]
    game.board.state.chosen_president = chosen
    log.info(
        "Player %s (%d) chose %s (%d) as next president" % (
            callback.from_user.first_name, callback.from_user.id, format_name(chosen.name), chosen.uid))
    bot.edit_message_text(
        '\u200Fشما %s را به‌عنوان نامزد بعدی ریاست‌جمهوری انتخاب کردید!' % format_name(chosen.name),
        callback.from_user.id,
        callback.message.message_id
    )
    bot.send_message(
        game.cid,
        '\u200Fرئیس‌جمهور %s، %s را به‌عنوان نامزد بعدی ریاست‌جمهوری انتخاب کرد.' %
        (format_name(game.board.state.president.name), format_name(chosen.name))
    )
    start_next_round(bot, game)


def action_inspect(bot, game):
    log.info('action_inspect called')
    strcid = str(game.cid)
    btns = []
    for uid in game.playerlist:
        if uid != game.board.state.president.uid and game.playerlist[uid].is_dead == False and uid not in game.board.state.inspected_uids:
            name = game.playerlist[uid].name
            btns.append([InlineKeyboardButton(name, callback_data=strcid + "_insp_" + str(uid))])

    if not btns:
        bot.send_message(
            game.board.state.president.uid,
            '\u200Fهمهٔ بازیکنان قبلاً بازرسی شده‌اند و گزینهٔ معتبری باقی نمانده است.'
        )
        bot.send_message(
            game.cid,
            '\u200Fهیچ بازیکن بازرسی‌نشده‌ای باقی نمانده است؛ نوبت بعدی آغاز می‌شود.'
        )
        start_next_round(bot, game)
        return

    inspectMarkup = InlineKeyboardMarkup(btns)
    bot.send_message(game.board.state.president.uid, game.board.print_board())
    bot.send_message(
        game.board.state.president.uid,
        '\u200Fباید عضویت حزبی یکی از بازیکنان را بررسی کنید. چه کسی را انتخاب می‌کنید؟',
        reply_markup=inspectMarkup
    )


def choose_inspect(bot, game, callback, answer):
    chosen = game.playerlist[answer]
    if answer in game.board.state.inspected_uids:
        bot.send_message(
            callback.from_user.id,
            '\u200Fاین بازیکن قبلاً بازرسی شده است. لطفاً بازیکن دیگری را انتخاب کنید.'
        )
        action_inspect(bot, game)
        return
    game.board.state.inspected_uids.add(answer)
    log.info("Party inspection completed in group %s", game.cid)
    bot.edit_message_text(
        '\u200F%s عضو حزب %s است.' % (format_name(chosen.name), chosen.party),
        callback.from_user.id,
        callback.message.message_id
    )
    bot.send_message(
        game.cid,
        '\u200Fرئیس‌جمهور %s، %s را بازرسی کرد.' %
        (format_name(game.board.state.president.name), format_name(chosen.name))
    )
    start_next_round(bot, game)


def start_next_round(bot, game):
    game.pending_step = [time() + 5, "round"]


class Tick:
    """Only the dispatcher thread mutates games, including delayed steps."""


def run_pending(bot, tick):
    for game in list(GamesController.games.values()):
        if any(item.get("retry_at", float("inf")) <= time() for item in game.outbox):
            flush(bot, game)
        if not game.pending_step or game.pending_step[0] > time():
            continue
        _, step, *args = game.pending_step
        game.pending_step = None
        messages = GameMessages(game)
        if step == "round":
            if game.board.state.chosen_president is None:
                increment_player_counter(game)
            start_round(messages, game)
        elif step == "board":
            messages.send_message(game.cid, game.board.print_board())
            game.pending_step = [time() + 3, "action", *args]
        elif step == "action":
            after_policy(messages, game, *args)
        flush(bot, game)


def end_game(bot, game, game_endcode):
    log.info('end_game called')
    ##
    # game_endcode:
    #   -2  fascists win by electing Hitler as chancellor
    #   -1  fascists win with 6 fascist policies
    #   0   not ended
    #   1   liberals win with 5 liberal policies
    #   2   liberals win by killing Hitler
    #   99  game cancelled
    #
    stats = load_stats()

    if game_endcode == 99:
        if GamesController.games[game.cid].board is not None:
            bot.send_message(game.cid, '\u200Fبازی لغو شد!\n\n%s' % game.print_roles())
            # bot.send_message(ADMIN, "Game of Secret Blue canceled in group %d" % game.cid)
            stats['cancelled'] = stats['cancelled'] + 1
        else:
            bot.send_message(game.cid, '\u200Fبازی لغو شد!')
    else:
        if game_endcode == -2:
            bot.send_message(
                game.cid,
                '\u200Fپایان بازی! فاشیست‌ها با انتخاب هیتلر به‌عنوان صدراعظم پیروز شدند!\n\n%s' %
                game.print_roles()
            )
            stats['fascwin_blue'] = stats['fascwin_blue'] + 1
        if game_endcode == -1:
            bot.send_message(
                game.cid,
                '\u200Fپایان بازی! فاشیست‌ها با تصویب ۶ سیاست فاشیستی پیروز شدند!\n\n%s' % game.print_roles()
            )
            stats['fascwin_policies'] = stats['fascwin_policies'] + 1
        if game_endcode == 1:
            bot.send_message(
                game.cid,
                '\u200Fپایان بازی! لیبرال‌ها با تصویب ۵ سیاست لیبرال پیروز شدند!\n\n%s' % game.print_roles()
            )
            stats['libwin_policies'] = stats['libwin_policies'] + 1
        if game_endcode == 2:
            bot.send_message(
                game.cid,
                '\u200Fپایان بازی! لیبرال‌ها با کشتن هیتلر پیروز شدند!\n\n%s' % game.print_roles()
            )
            stats['libwin_kill'] = stats['libwin_kill'] + 1

            # bot.send_message(ADMIN, "Game of Secret Blue ended in group %d" % game.cid)

    save_stats(stats)
    game.dateinitvote = None
    game.finished = True
    game.prompts.clear()
    game.pending_step = None


def inform_players(bot, game, cid, player_number):
    log.info('inform_players called')
    bot.send_message(
        cid,
        '\u200Fبازی با %d بازیکن آغاز شد!\n%s\n\u200Fنقش مخفی خود را در گفت‌وگوی خصوصی با بات ببینید!' %
        (player_number, print_player_info(player_number))
    )
    available_roles = list(playerSets[player_number]["roles"])  # copy not reference because we need it again later
    for uid in game.playerlist:
        random_index = randrange(len(available_roles))
        role = available_roles.pop(random_index)
        party = get_membership(role)
        game.playerlist[uid].role = role
        game.playerlist[uid].party = party
        bot.send_message(
            uid,
            '\u200Fنقش مخفی شما: %s\nعضویت حزبی شما: %s' % (role, party)
        )


def print_player_info(player_number):
    if player_number == 5:
        return '\u200F۳ لیبرال، ۱ فاشیست و هیتلر در بازی حضور دارند. هیتلر می‌داند فاشیست چه کسی است.'
    elif player_number == 6:
        return '\u200F۴ لیبرال، ۱ فاشیست و هیتلر در بازی حضور دارند. هیتلر می‌داند فاشیست چه کسی است.'
    elif player_number == 7:
        return '\u200F۴ لیبرال، ۲ فاشیست و هیتلر در بازی حضور دارند. هیتلر نمی‌داند فاشیست‌ها چه کسانی هستند.'
    elif player_number == 8:
        return '\u200F۵ لیبرال، ۲ فاشیست و هیتلر در بازی حضور دارند. هیتلر نمی‌داند فاشیست‌ها چه کسانی هستند.'
    elif player_number == 9:
        return '\u200F۵ لیبرال، ۳ فاشیست و هیتلر در بازی حضور دارند. هیتلر نمی‌داند فاشیست‌ها چه کسانی هستند.'
    elif player_number == 10:
        return '\u200F۶ لیبرال، ۳ فاشیست و هیتلر در بازی حضور دارند. هیتلر نمی‌داند فاشیست‌ها چه کسانی هستند.'


def inform_fascists(bot, game, player_number):
    log.info('inform_fascists called')

    for uid in game.playerlist:
        role = game.playerlist[uid].role
        if role == ROLE_FASCIST:
            fascists = game.get_fascists()
            if player_number > 6:
                fstring = ""
                for f in fascists:
                    if f.uid != uid:
                        fstring += format_name(f.name) + "، "
                fstring = fstring[:-2]
                bot.send_message(uid, '\u200Fدیگر فاشیست‌ها: %s' % fstring)
            blue = game.get_blue()
            bot.send_message(uid, '\u200Fنقش هیتلر را %s دارد.' % format_name(blue.name))
        elif role == ROLE_HITLER:
            if player_number <= 6:
                fascists = game.get_fascists()
                bot.send_message(uid, '\u200Fهم‌حزبی فاشیست شما: %s' % format_name(fascists[0].name))
        elif role == ROLE_LIBERAL:
            pass
        else:
            log.error("inform_fascists: can\'t handle the role %s" % role)


def get_membership(role):
    log.info('get_membership called')
    if role in (ROLE_FASCIST, ROLE_HITLER):
        return PARTY_FASCIST
    elif role == ROLE_LIBERAL:
        return PARTY_LIBERAL
    else:
        return None


def increment_player_counter(game):
    log.info('increment_player_counter called')
    if game.board.state.player_counter < len(game.player_sequence) - 1:
        game.board.state.player_counter += 1
    else:
        game.board.state.player_counter = 0


def shuffle_policy_pile(bot, game):
    log.info('shuffle_policy_pile called')
    if len(game.board.policies) < 3:
        game.board.discards += game.board.policies
        game.board.policies = random.sample(game.board.discards, len(game.board.discards))
        game.board.discards = []
        bot.send_message(
            game.cid,
            '\u200Fکمتر از ۳ کارت باقی مانده بود. کارت‌های باقی‌مانده را با کارت‌های دورریز بُر زدم.'
        )


def handle_choice(bot, update):
    callback = update.callback_query
    uid = callback.from_user.id
    cid = (callback.data or "").partition(":")[0]
    game = GamesController.games.get(int(cid)) if cid.startswith("-") and cid[1:].isdecimal() else None
    choice = None
    if game and callback.message and callback.message.chat_id == uid:
        choice = game.prompts.get(uid, {}).get(callback.data)
    try:
        bot.answer_callback_query(callback.id, text=None if choice else "\u200Fاین گزینه دیگر معتبر نیست.")
    except (TelegramError, OSError):
        logger.warning("Could not acknowledge callback", exc_info=True)
    if not choice:
        return

    # Resolve only the server-side choice. Never interpret a user-supplied action.
    del game.prompts[uid]
    game.outbox = [item for item in game.outbox if not (item["uid"] == uid and item.get("rows"))]
    messages = GameMessages(game)
    action = choice.split("_", 1)[1]
    if "_" in action:
        kind, target = action.split("_")
        handler = {"chan": nominate_chosen_chancellor, "kill": choose_kill,
                   "choo": choose_choose, "insp": choose_inspect}[kind]
        handler(messages, game, callback, int(target))
    elif action in VOTE_LABELS:
        handle_voting(messages, game, callback, action)
    elif action in ("yesveto", "noveto"):
        choose_veto(messages, game, callback, action)
    else:
        choose_policy(messages, game, callback, action)
    flush(bot, game)


def error(bot, update, error):
    logger.error("Update processing failed", exc_info=(type(error), error, error.__traceback__))


def main():
    GamesController.init(recover=True)
    updater = Updater(TOKEN)

    # Get the dispatcher to register handlers
    dp = updater.dispatcher

    # on different commands - answer in Telegram
    dp.add_handler(CommandHandler("start", Commands.command_start))
    dp.add_handler(CommandHandler("help", Commands.command_help))
    dp.add_handler(CommandHandler("board", Commands.command_board))
    dp.add_handler(CommandHandler("rules", Commands.command_rules))
    dp.add_handler(CommandHandler("version", Commands.command_version))
    dp.add_handler(CommandHandler("ping", Commands.command_ping))
    dp.add_handler(CommandHandler("symbols", Commands.command_symbols))
    dp.add_handler(CommandHandler("stats", Commands.command_stats))
    dp.add_handler(CommandHandler("newgame", Commands.command_newgame))
    dp.add_handler(CommandHandler("startgame", Commands.command_startgame))
    dp.add_handler(CommandHandler("cancelgame", Commands.command_cancelgame))
    dp.add_handler(CommandHandler("join", Commands.command_join))
    dp.add_handler(CommandHandler("votes", Commands.command_votes))
    dp.add_handler(CommandHandler("calltovote", Commands.command_calltovote))

    dp.add_handler(CommandHandler("resume", Commands.command_resume))
    dp.add_handler(CallbackQueryHandler(handle_choice))
    dp.add_handler(TypeHandler(Tick, run_pending))
    updater.job_queue.run_repeating(lambda bot, job: updater.update_queue.put(Tick()), 1)
    for game in list(GamesController.games.values()):
        if game.outbox:
            flush(updater.bot, game, retry=True)

    # log all errors
    dp.add_error_handler(error)

    # Start the Bot
    updater.start_polling()

    # Run the bot until the you presses Ctrl-C or the process receives SIGINT,
    # SIGTERM or SIGABRT. This should be used most of the time, since
    # start_polling() is non-blocking and will stop the bot gracefully.
    updater.idle()


if __name__ == '__main__':
    main()
