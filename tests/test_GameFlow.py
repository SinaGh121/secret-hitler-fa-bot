import datetime
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import Commands
import GamesController
import MainController as flow
from Boardgamebox.Game import Game
from Boardgamebox.Player import Player, format_name
from Constants import Config
from Constants.Cards import POLICY_FASCIST, POLICY_LIBERAL, ROLE_HITLER, ROLE_LIBERAL
from GameMessages import GameMessages, flush


class GameFlow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        stats = patch.object(Config, "STATS", str(Path(folder.name) / "stats.json"))
        stats.start()
        self.addCleanup(stats.stop)
        GamesController.init()
        self.bot = Mock()

    def start(self, n=5, cid=-10):
        game = GamesController.games[cid] = Game(cid, 1)
        for uid in range(1, n + 1):
            game.add_player(uid, Player("سینا" if uid < 3 else f"P.{uid}", uid))
        Commands.command_startgame(self.bot, SimpleNamespace(
            message=SimpleNamespace(chat_id=cid, from_user=SimpleNamespace(id=1))))
        return game

    def click(self, uid, token):
        query = SimpleNamespace(id="q", data=token, from_user=SimpleNamespace(id=uid, first_name="P"),
                                message=SimpleNamespace(message_id=7, chat_id=uid))
        flow.handle_choice(self.bot, SimpleNamespace(callback_query=query))

    def select(self, game, uid, action):
        token = next(t for t, value in game.prompts[uid].items() if value == f"{game.cid}_{action}")
        self.click(uid, token)
        return token

    def nominate(self, game, target=None):
        uid = game.board.state.nominated_president.uid
        if target is None:
            options = game.prompts[uid].values()
            target = next(p.uid for p in game.player_sequence
                          if p.role == ROLE_LIBERAL and f"{game.cid}_chan_{p.uid}" in options)
        self.select(game, uid, f"chan_{target}")

    def vote(self, game, yes=True):
        for p in game.player_sequence:
            self.select(game, p.uid, "Ja" if yes else "Nein")

    def tick(self, game):
        game.pending_step[0] = 0
        flow.run_pending(self.bot, flow.Tick())

    def test_role_counts_chaos_and_law_for_all_sizes(self):
        for n in range(5, 11):
            with self.subTest(n=n):
                game = self.start(n, -n)
                state = game.board.state
                self.assertEqual(len(game.get_fascists()), (n - 3) // 2)
                self.assertEqual(len(game.board.policies), 17)
                for _ in range(3):
                    self.nominate(game)
                    self.vote(game, False)
                    while game.pending_step:
                        self.tick(game)
                self.assertEqual(state.failed_votes, 0)
                self.assertIsNone(state.chancellor)
                self.assertEqual(state.liberal_track + state.fascist_track, 1)
                self.nominate(game)
                self.vote(game)
                token = self.select(game, state.president.uid, state.drawn_policies[0])
                self.click(state.president.uid, token)
                self.assertEqual(len(state.drawn_policies), 2)
                self.select(game, state.chancellor.uid, state.drawn_policies[0])
                self.assertEqual(state.liberal_track + state.fascist_track, 2)
                self.assertEqual(len(game.board.discards), 2)

    def test_keyboard_identity_restart_and_replay(self):
        game = self.start()
        uid = game.board.state.nominated_president.uid
        markup = self.bot.send_message.call_args.kwargs["reply_markup"]
        token = markup.inline_keyboard[0][0].callback_data
        self.assertLessEqual(len(token.encode()), 64)
        self.click(uid % 5 + 1, token)
        self.click(uid, "-10_chan_1")
        self.assertIsNone(game.dateinitvote)
        self.click(uid, token)
        self.click(uid, token)
        self.select(game, 1, "Ja")
        GamesController.init(recover=True)
        game = GamesController.games[-10]
        self.assertEqual(game.board.state.last_votes, {1: "Ja"})
        self.assertIs(game.board.state.nominated_president, game.playerlist[uid])
        self.assertNotIn(1, game.prompts)
        old = next(iter(game.prompts[2]))
        Commands.command_cancelgame(self.bot, SimpleNamespace(
            message=SimpleNamespace(chat_id=-10, from_user=SimpleNamespace(id=1))))
        game = self.start()
        self.nominate(game)
        self.click(2, old)
        self.assertFalse(game.board.state.last_votes)

    def test_private_retry_after_restart(self):
        game = self.start()
        self.nominate(game)
        self.vote(game)
        state = game.board.state
        uid = state.chancellor.uid

        def fail(recipient, *args, **kwargs):
            if recipient == uid:
                raise TimeoutError()

        self.bot.send_message.side_effect = fail
        with self.assertLogs("GameMessages", level="ERROR"):
            self.select(game, state.president.uid, state.drawn_policies[0])
        self.bot.send_message.side_effect = None
        GamesController.init(recover=True)
        restored = GamesController.games[-10]
        self.assertEqual(restored.board.state.drawn_policies, state.drawn_policies)
        self.assertEqual(len(restored.outbox), 1)
        Commands.command_resume(self.bot, SimpleNamespace(
            message=SimpleNamespace(chat_id=uid, chat=SimpleNamespace(type="private"))))
        self.assertFalse(restored.outbox)
        self.select(restored, uid, state.drawn_policies[0])
        self.assertEqual(restored.board.state.drawn_policies, [])

    def test_veto_and_chaos(self):
        for accept in (True, False):
            game = self.start()
            state = game.board.state
            state.fascist_track = 5
            state.failed_votes = 2
            game.board.policies = [POLICY_LIBERAL] * 4
            game.board.discards = [POLICY_LIBERAL] * 2
            self.nominate(game)
            self.vote(game)
            self.select(game, state.president.uid, POLICY_LIBERAL)
            self.select(game, state.chancellor.uid, "veto")
            self.select(game, state.president.uid, "yesveto" if accept else "noveto")
            if accept:
                self.assertEqual(len(game.board.policies), 5)
                self.assertIsNone(state.president)
            else:
                self.assertNotIn("-10_veto", game.prompts[state.chancellor.uid].values())
                self.select(game, state.chancellor.uid, POLICY_LIBERAL)
            self.assertEqual(state.failed_votes, 0)
            self.assertEqual(state.liberal_track, 1)

    def test_special_election_and_independent_timer(self):
        game = self.start(7)
        other = self.start(6, -20)
        state = game.board.state
        state.fascist_track = 2
        game.board.policies[:3] = [POLICY_FASCIST] * 3
        self.nominate(game)
        self.vote(game)
        self.select(game, state.president.uid, POLICY_FASCIST)
        self.select(game, state.chancellor.uid, POLICY_FASCIST)
        self.tick(game)
        self.tick(game)
        chosen = game.player_sequence[3]
        self.select(game, state.president.uid, f"choo_{chosen.uid}")
        self.nominate(other)
        self.assertIsNotNone(other.dateinitvote)
        GamesController.init(recover=True)
        game = GamesController.games[-10]
        self.tick(game)
        self.assertEqual(game.board.state.nominated_president.uid, chosen.uid)
        self.nominate(game)
        self.vote(game, False)
        self.tick(game)
        self.assertIs(game.board.state.nominated_president, game.player_sequence[1])

    def test_inspection_is_single_use_and_party_only(self):
        game = self.start(9)
        state = game.board.state
        state.president = next(p for p in game.player_sequence if p.role == ROLE_LIBERAL)
        game.prompts.clear()
        uid = game.get_blue().uid
        messages = GameMessages(game)
        flow.action_inspect(messages, game)
        self.select(game, state.president.uid, f"insp_{uid}")
        self.assertNotIn(ROLE_HITLER, self.bot.edit_message_text.call_args.args[0])
        flow.action_inspect(messages, game)
        self.assertNotIn(f"-10_insp_{uid}", game.prompts[state.president.uid].values())

    def test_all_wins_stop_immediately(self):
        for policy, track, count in [(POLICY_LIBERAL, "liberal_track", 4),
                                     (POLICY_FASCIST, "fascist_track", 5)]:
            game = self.start()
            setattr(game.board.state, track, count)
            game.board.policies = []
            messages = GameMessages(game)
            flow.enact_policy(messages, game, policy, True)
            flush(self.bot, game)
            self.assertIn("پایان بازی", self.bot.send_message.call_args.args[1])
            self.assertNotIn(game.cid, GamesController.games)
        game = self.start()
        game.board.state.fascist_track = 3
        if game.board.state.nominated_president == game.get_blue():
            self.nominate(game)
            self.vote(game, False)
            self.tick(game)
        self.nominate(game, game.get_blue().uid)
        self.vote(game)
        self.assertNotIn(game.cid, GamesController.games)
        game = self.start()
        game.prompts.clear()
        game.board.state.president = next(p for p in game.player_sequence if p.role == ROLE_LIBERAL)
        flow.action_kill(GameMessages(game), game)
        self.select(game, game.board.state.president.uid, f"kill_{game.get_blue().uid}")
        self.assertNotIn(game.cid, GamesController.games)
        for key in ("libwin_policies", "fascwin_policies", "fascwin_blue", "libwin_kill"):
            self.assertEqual(Config.load_stats()[key], 1)

    def test_persian_and_direction_marks(self):
        game = self.start()
        self.assertEqual(game.playerlist[2].name, "سینا (2)")
        self.assertEqual(format_name("سینا"), "سینا")
        self.assertEqual(flow._format_vote_line("Ali.2", "Ja"), "\u200F\u2066Ali.2\u2069 رأی موافق داد.\n")
        self.assertTrue(all(line.startswith("\u061C\u200E/") for line in Commands.commands))
        self.assertIn("\u200F⬜️", "".join(Commands.symbols))
        self.nominate(game)
        update = SimpleNamespace(message=SimpleNamespace(chat_id=game.cid))
        Commands.command_votes(self.bot, update)
        self.assertIn("یک دقیقه", self.bot.send_message.call_args.args[1])
        game.dateinitvote -= datetime.timedelta(seconds=61)
        game.playerlist[1].name = "A&B"
        Commands.command_calltovote(self.bot, update)
        self.assertIn("\u2066A&amp;B\u2069", self.bot.send_message.call_args.kwargs["text"])

    def test_tie_preserves_previous_government_and_term_limits(self):
        game = self.start(6)
        state = game.board.state
        state.president, state.chancellor = game.player_sequence[2:4]
        self.nominate(game)
        for i, player in enumerate(game.player_sequence):
            self.select(game, player.uid, "Ja" if i < 3 else "Nein")
        self.assertEqual(state.failed_votes, 1)
        self.tick(game)
        options = game.prompts[state.nominated_president.uid].values()
        self.assertNotIn(f"-10_chan_{state.president.uid}", options)
        self.assertNotIn(f"-10_chan_{state.chancellor.uid}", options)
        removed = game.player_sequence.pop()
        removed.is_dead = True
        flow.choose_chancellor(GameMessages(game), game)
        options = game.prompts[state.nominated_president.uid].values()
        self.assertIn(f"-10_chan_{state.president.uid}", options)
        self.assertNotIn(f"-10_chan_{state.chancellor.uid}", options)
        self.assertNotIn(f"-10_chan_{removed.uid}", options)

    def test_automatic_retry_preserves_keyboard(self):
        game = self.start()
        self.nominate(game)
        uid = game.board.state.nominated_president.uid
        self.bot.send_message.side_effect = TimeoutError()
        with self.assertLogs("GameMessages", level="ERROR"):
            self.vote(game)
        choices = game.prompts[uid].copy()
        self.bot.send_message.side_effect = None
        for item in game.outbox:
            item["retry_at"] = 0
        flow.run_pending(self.bot, flow.Tick())
        self.assertEqual(choices, game.prompts[uid])
        self.assertFalse(game.outbox)

    def test_chaos_ignores_power_and_peek_keeps_order(self):
        game = self.start()
        state = game.board.state
        state.president, state.chancellor = game.player_sequence[:2]
        state.fascist_track = 2
        game.prompts.clear()
        messages = GameMessages(game)
        original = game.board.policies.copy()
        flow.action_policy(messages, game)
        self.assertEqual(game.board.policies, original)
        game.board.policies[0] = POLICY_FASCIST
        flow.do_anarchy(messages, game)
        with patch.object(flow, "action_policy") as peek:
            self.tick(game)
            self.tick(game)
            peek.assert_not_called()
        self.assertEqual(state.fascist_track, 3)
        self.assertIsNone(state.president)
        self.assertIsNone(state.chancellor)
        self.assertEqual(game.pending_step[1], "round")
