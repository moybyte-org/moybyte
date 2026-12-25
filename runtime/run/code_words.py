"""The code highlighter's words (#24): the token classes, which their MOY64
palette indices name, and the words each language colours, installed into
the text view's C highlight (native/moy_ui/moy_ui_text.c) as this module is
imported. The console imports it at boot, so a python or lua document a
text view shows is coloured wherever it is drawn, before the Editor or the
mode table (text_modes.py) loads; the Code tab reads its classes from here."""

import ui_draw as _ui_draw
from cart_verbs import CART_VERBS as _CART_VERBS, WORLD_VERBS as _WORLD_VERBS

_HL_TEXT = 6        # light_grey -- identifiers, operators, punctuation (default)
_HL_KEYWORD = 12    # blue
_HL_STRING = 11     # green
_HL_NUMBER = 9      # orange
_HL_COMMENT = 5     # dark_grey
_HL_BUILTIN = 14    # pink -- the cart drawing verbs stand out

_HL_KEYWORDS = (
    "False", "None", "True", "and", "as", "assert", "break", "class",
    "continue", "def", "del", "elif", "else", "except", "finally", "for",
    "from", "global", "if", "import", "in", "is", "lambda", "nonlocal", "not",
    "or", "pass", "raise", "return", "try", "while", "with", "yield",
)
_HL_LUA_KEYWORDS = (
    "and", "break", "do", "else", "elseif", "end", "false", "for", "function",
    "goto", "if", "in", "local", "nil", "not", "or", "repeat", "return",
    "then", "true", "until", "while",
)
# Cart-API verbs + the common builtins a kid actually types.
#
# The verb half is DERIVED (runtime/run/cart_verbs' two lists, CART_VERBS pinned against
# make_api's real namespace by a test) rather than retyped. It used to be a
# hand-kept copy under a comment reading "keep roughly in sync with make_api";
# it had drifted to 37 names against make_api's 62, and still highlighted
# `pset`, which was renamed `pix` long enough ago that no cart uses it.
#
# The LANGUAGE builtins below stay local -- they are what a kid types that the
# cart API does not define, so they are this module's own vocabulary and have
# no business in a cart-verb list.
_HL_LANG_BUILTINS = (
    "abs", "min", "max", "sin", "cos", "range", "len", "int", "str", "float",
    "round", "sqrt", "bool",
)
_HL_BUILTINS = _CART_VERBS + _WORLD_VERBS + _HL_LANG_BUILTINS
# The classes in the text view's tone order (moy_ui_text.h's MOY_UI_TT_*), and
# each language's words in it: the builtins, then the keywords over them.
_HL_CLASSES = (_HL_TEXT, _HL_KEYWORD, _HL_STRING, _HL_NUMBER, _HL_COMMENT, _HL_BUILTIN)
for _lang, _kw in (("python", _HL_KEYWORDS), ("lua", _HL_LUA_KEYWORDS)):
    _ui_draw.text_words(_lang, _HL_BUILTINS, _HL_CLASSES.index(_HL_BUILTIN))
    _ui_draw.text_words(_lang, _kw, _HL_CLASSES.index(_HL_KEYWORD))
