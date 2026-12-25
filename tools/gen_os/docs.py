"""docs/api_reference.md's regions: the permissions, the error codes, the C
library, the roles and the UI tree's names (reference.py writes its rows)."""

from .table import door_rows, perm_tiers, role_of, verb_of

NONE = "—"


def _cell(names):
    return ", ".join("`%s`" % n for n in names) if names else ""


def _perm_name(p):
    """A permission as a manifest spells it: `files` also as `files:<folder>`,
    a lease only as `lease:<resource>`."""
    if p["grants"] == "lease":
        return "`%s:<resource>`" % p["perm"]
    if p["grants"] == "role:files":
        return "`%s`, `%s:<folder>`" % (p["perm"], p["perm"])
    return "`%s`" % p["perm"]


def doc_perms(src):
    """The permission table: each permission, what the app holds and
    the tiers that may hold it, consecutive rows that say the same sharing a
    line."""
    lines = []
    for p in src["permissions"]:
        tiers = ", ".join(perm_tiers(p, src))
        if lines and lines[-1][1:] == [p["doc"], tiers]:
            lines[-1][0] += ", " + _perm_name(p)
        else:
            lines.append([_perm_name(p), p["doc"], tiers])
    return (["| permission | what the app holds | tiers |", "|---|---|---|"]
            + ["| %s | %s | %s |" % tuple(x) for x in lines])


def doc_roles(src):
    """The roles an AppContext carries, the shipped apps' own."""
    o = ["| role | what it is | granted by | verbs |", "|---|---|---|---|"]
    for x in src["roles"]:
        if not x.get("ctx"):
            continue
        verbs = ", ".join("`%s()`" % verb_of(r) for r in door_rows(src)
                          if role_of(r) == x["role"])
        perm = next((p["perm"] for p in src["permissions"]
                     if p["grants"] == "role:" + x["role"]), None)
        o.append("| `ctx.%s` | %s | %s | %s |" % (x["role"], x.get("doc", ""),
                                                 "`%s`" % perm if perm else "the shell", verbs))
    return o


def doc_errors(src):
    """The answer codes, as each language meets one."""
    o = ["| code | means | a wasm program | errno, a WASI or native program | Python |", "|---|---|---|---|---|"]
    for e in src["errors"]:
        if not e["n"]:
            continue
        py = e.get("py")
        if py == "OSError" and e.get("errno"):
            py = "OSError(%s)" % e["errno"]
        o.append("| `%s` | %s | -%d | %s | %s |" % (
            e["code"], e["doc"], e["n"], "`E%s`" % e["os"] if e.get("os") else NONE,
            "`%s`" % py if py else NONE))
    return o


def doc_posix(src):
    """The C library a native module calls, by the permission it answers under."""
    by = {}
    for r in src["rows"]:
        if r.get("kind") == "posix" and not r["name"].startswith("__"):
            by.setdefault(r.get("perm"), []).append(r["name"])
    return ["- %s: %s." % ("under `%s`" % p if p else "always", _cell(names)) for p, names in by.items()]


def _shell(d):
    return d.get("owner") == "shell"


def _type(t, shell=()):
    """A prop's type: a word prop its words, but the shell's own."""
    if not t.startswith(("word:", "int|word:")):
        return t.replace("|", " or ").replace("list:", "list of ")
    pre = "int or " if t.startswith("int|") else ""
    return pre + " ".join('`"%s"`' % x for x in t.split(":", 1)[1].split(",") if x not in shell)


def _props(ps):
    return ", ".join("`%s` %s" % (p, _type(d["type"], d.get("shell_words", ()))) for p, d in ps.items()
                     if not _shell(d))


def kind_props(d):
    """Kind `d`'s head and its props, each with its type: an app's own."""
    head = d["head"]
    if isinstance(head, dict):
        head = head["python"]
    said = "head %s%s" % (head, ", optional" if d.get("head_optional") else "") if head else ""
    if "made_by" in d:
        said += ", made by its parent"
    return "; ".join(x for x in (said, _props(d["props"])) if x) or NONE


def _shell_names(contract):
    out = []
    for k, d in contract["kinds"].items():
        if _shell(d):
            out.append("the kind `%s`" % k)
            continue
        for p, pd in d["props"].items():
            if _shell(pd):
                out.append("`%s=` on a `%s`" % (p, k))
            out += ['`%s="%s"` on a `%s`' % (p, w, k) for w in pd.get("shell_words", ())]
    out += ["the app field `%s`" % f for f, d in contract["app_fields"].items() if _shell(d)]
    return out + ["the role `%s`" % r for r, d in contract["roles"].items() if _shell(d)]


def doc_ui_names(c):
    """The UI tree's names that are no call: what every node, an action and
    an app take, the roles, the system values, the codes and the retired."""
    def names(d):
        return _cell([n for n, x in d.items() if not isinstance(x, dict) or not _shell(x)])
    return [
        "- **Every node but the page:** %s. **A child of a row or a grid:** %s." % (
            _props(c["common_props"]), _cell(c["child_props"])),
        "- **An action:** %s. **A hook:** %s." % (_props(c["action_props"]), _props(c["hook_props"])),
        "- **`takes=`:** %s. **`off=`:** %s." % (_cell(c["takes"]), _cell(c["offs"])),
        "- **Roles an action's keys name (`\"role:search\"`):** %s." % names(c["roles"]),
        "- **`ui.app`'s fields:** %s." % names(c["app_fields"]),
        "- **System values (`ui.sys`, `{@desk}`):** %s." % ", ".join(
            "`%s` %s" % x for x in c["system_values"].items()),
        "- **Error codes** (`docs/app_api_v1.md` §3, Errors, has each): %s." % ", ".join(sorted(c["codes"])),
        "- **Codes kept for later**, never raised: %s." % ", ".join(sorted(c["reserved_codes"])),
        "- **Retired**, each refused with its replacement (N04): %s." % "; ".join(
            "%s %s" % (sec.replace("_", " "), _cell(sorted(ns))) for sec, ns in c["retired"].items()),
        "- **The shell's own**, refused in an app (N09, K01): %s." % ", ".join(_shell_names(c)),
    ]
