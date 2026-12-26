"""Works offline on a Zero (runtime/carts/console_copy.py): the choice is the
store's `system/console_offline`, and the add-on step is zero_host.make_addon's.
An image that stages no copy of this module (the C3, with no updater to fetch
the add-on by) offers none."""

import console_copy
import zero_host as _zh

FILE = _zh.SYSTEM_DIR + "/console_offline"


def chosen():
    """Whether this board's owner asked for the console's own copy."""
    return console_copy.ConsoleCopy(None, None, FILE).chosen()


class Offline(console_copy.ConsoleCopy):
    def __init__(self, addon, root):
        console_copy.ConsoleCopy.__init__(self, addon, root, FILE, _zh.SEED_RESERVE)

    def free(self):
        return _zh._free_bytes(self.root)
