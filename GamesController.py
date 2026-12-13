"""Single-dispatcher game registry and restart snapshots."""
import datetime
from pathlib import Path
import json

from Boardgamebox.Board import Board
from Boardgamebox.Game import Game
from Boardgamebox.Player import Player
from Constants import Config

games = {}
PLAYER_FIELDS = ("president", "chancellor", "nominated_president",
                 "nominated_chancellor", "chosen_president")


def snapshot(game):
    data = dict(vars(game))
    data["playerlist"] = [vars(p) for p in game.playerlist.values()]
    data["player_sequence"] = [p.uid for p in game.player_sequence]
    if game.dateinitvote:
        data["dateinitvote"] = game.dateinitvote.isoformat()
    if game.board:
        state = dict(vars(game.board.state))
        for key in PLAYER_FIELDS:
            if state[key]:
                state[key] = state[key].uid
        state["not_blues"] = [p.uid for p in state["not_blues"]]
        state["inspected_uids"] = list(state["inspected_uids"])
        data["board"] = dict(state=state, policies=game.board.policies,
                             discards=game.board.discards)
    return data


def restore(data):
    game = Game(data["cid"], data["initiator"])
    for fields in data["playerlist"]:
        player = Player(fields["name"], fields["uid"])
        vars(player).update(fields)
        game.playerlist[player.uid] = player
    game.player_sequence = [game.playerlist[i] for i in data["player_sequence"]]
    game.prompts = {int(k): v for k, v in data["prompts"].items()}
    game.finished = data["finished"]
    game.outbox = data["outbox"]
    game.pending_step = data["pending_step"]
    if data["dateinitvote"]:
        game.dateinitvote = datetime.datetime.fromisoformat(data["dateinitvote"])
    if data["board"]:
        board = game.board = Board(len(game.playerlist), game)
        board.policies = data["board"]["policies"]
        board.discards = data["board"]["discards"]
        state = data["board"]["state"].copy()
        for key in PLAYER_FIELDS:
            if state[key] is not None:
                state[key] = game.playerlist[state[key]]
        state["not_blues"] = [game.playerlist[i] for i in state["not_blues"]]
        state["inspected_uids"] = set(state["inspected_uids"])
        state["last_votes"] = {int(k): v for k, v in state["last_votes"].items()}
        vars(board.state).update(state)
    return game


def _path():
    return Path(Config.STATS).with_suffix(".games.json")


def save():
    Config.write_json(_path(), [snapshot(game) for game in games.values()])


def init(recover=False):
    games.clear()
    if recover and _path().exists():
        for data in json.loads(_path().read_text(encoding="utf-8")):
            game = restore(data)
            games[game.cid] = game
