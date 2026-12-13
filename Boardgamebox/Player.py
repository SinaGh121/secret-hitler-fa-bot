LRI = "\u2066"
PDI = "\u2069"


def _needs_ltr_isolate(text):
    for ch in text:
        if ("A" <= ch <= "Z") or ("a" <= ch <= "z") or ("0" <= ch <= "9") or ch in "._-":
            return True
    return False


def format_name(text):
    return f"{LRI}{text}{PDI}" if _needs_ltr_isolate(text) else text


class Player(object):
    def __init__(self, name, uid):
        self.name = name
        self.uid = uid
        self.role = None
        self.party = None
        self.is_dead = False
        self.inspected_players = {}
