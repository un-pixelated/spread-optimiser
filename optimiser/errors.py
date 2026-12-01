"""Errors the user can fix, printed by spread.py without a traceback."""

import difflib


class UserError(Exception):
    """A problem with the user's setup or config, with an optional fix-it hint."""

    def __init__(self, message, hint=None):
        super().__init__(message)
        self.hint = hint


class ConfigError(UserError):
    """A config value that can't be used."""


class BridgeError(UserError):
    """The Node damage-calc bridge couldn't run."""


class CalcError(BridgeError):
    """The bridge rejected one request, e.g. an unknown Pokémon or move."""


def require(condition, message, hint=None):
    if not condition:
        raise ConfigError(message, hint)


def did_you_mean(value, options, cutoff=0.6) -> str:
    """' -- did you mean X?' naming the closest option, or '' if none is close."""
    if not isinstance(value, str):
        return ""
    by_lower = {str(option).lower(): option for option in options}
    match = difflib.get_close_matches(value.lower(), by_lower, n=1, cutoff=cutoff)
    return f" -- did you mean {by_lower[match[0]]!r}?" if match else ""
