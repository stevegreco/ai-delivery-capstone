"""PreToolUse hook (W8-08): refuse shell commands that would change the dataset or `.env`.

The deny rules in .claude/settings.json stop the file-editing tools; this covers Bash. It reads the
command without running it, so it is a guardrail against mistakes, not a sandbox: a script file that
writes to the dataset is not seen. Reading, searching and copying out are allowed.

Standard library only: it runs before every shell command, outside the project's environment.
"""

import glob
import json
import os
import re
import sys

DATASET = "Capstone4_AI_Delivery_Assurance_Test_Engineering_Dataset"

ANY_ARG = {"rm", "rmdir", "unlink", "shred", "mv", "touch", "tee", "truncate", "chmod", "chown",
           "mkdir", "patch", "dd"}                          # change every path they are given
LAST_ARG = {"cp", "ln", "install", "rsync", "scp", "ditto"}  # change only the destination
OUTPUT_FLAG = {"curl": {"-o", "--output", "--output-dir"},
               "wget": {"-O", "-P", "--output-document", "--directory-prefix"},
               "sort": {"-o", "--output"}, "unzip": {"-d"}, "tar": {"-C", "--directory"}}
# rsync flags whose value is the next word, so it isn't mistaken for the destination.
RSYNC_VALUE = {"--exclude", "--include", "--filter", "-f", "-e", "--rsh", "--exclude-from",
               "--include-from", "--files-from"}
GIT_WRITES = {"checkout", "restore", "rm", "mv"}
SHELLS = {"bash", "sh", "zsh"}
INTERPRETER = re.compile(r"(python|node|ruby|perl)[\d.]*$")
# Words that stand before the real command: `sudo rm`, `do rm`, `uv run python`.
PREFIXES = {"sudo", "env", "command", "exec", "time", "nohup", "xargs", "uv", "run", "do", "then",
            "else", "if", "while", "!", "{"}
CODE_WRITES = re.compile(
    r"""open\([^)]*,\s*(?:mode\s*=\s*)?['"][rbt]*[wax+]|\.open\(\s*['"][rbt]*[wax+]|write_text"""
    r"""|write_bytes|writeFile|appendFile|unlink|rmtree|os\.(?:remove|rename|replace)|\.rename\("""
    r"""|\.touch\(|shutil\.(?:copy|move)|to_csv|to_excel|rmSync|File\.write""")

# A whole string that is a protected path, not prose that mentions one.
CODE_PATH = re.compile(rf"""['"](?:[^'"\s]*{DATASET}[^'"\s]*|(?:[^'"\s]*/)?\.env)['"]""", re.I)

HEREDOC = re.compile(r"(?<!<)<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n(.*?)^[ \t]*\2[ \t]*$", re.S | re.M)
TOKEN = re.compile(
    r"""(?P<space>[ \t\r]+|\\\n|(?<![^\s;&|()])\#[^\n]*)"""
    r"""|(?P<redirect>&>>?|>>?[|&]?|<<<|<<-?|<[&>]?)"""
    r"""|(?P<end>[;&|()\n]+)"""
    r"""|(?P<word>(?:\\.|'[^']*'|"(?:\\.|[^"\\])*"|[^\s;&|()<>'"\\])+|.)""", re.S)
QUOTED = re.compile(r"""\\(.)|'([^']*)'|"((?:\\.|[^"\\])*)\"""", re.S)


def unquote(word):
    return QUOTED.sub(lambda m: next(g for g in m.groups() if g is not None), word)


def resolve(word, cwd):
    """Every path a word can mean: globs are expanded and symlinks followed."""
    path = os.path.normpath(os.path.join(cwd, os.path.expanduser(word)))
    found = [path, *(glob.glob(path) if re.search(r"[*?[]", path) else [])]
    return found + [os.path.realpath(p) for p in found]


def is_protected(word, cwd):
    # Lower case because the macOS file system ignores case.
    for value in {word, word.partition("=")[2]} - {""}:
        for path in resolve(value, cwd):
            parts = path.lower().split(os.sep)
            if DATASET.lower() in parts or parts[-1] == ".env":
                return True
    return False


def holds_dataset(word, cwd):
    """True for any folder above a dataset copy: changing all of it changes the dataset too."""
    above = [cwd]
    while above[-1] != os.path.dirname(above[-1]):
        above.append(os.path.dirname(above[-1]))
    copies = [d for d in above if os.path.isdir(os.path.join(d, DATASET))]
    return any(os.path.isdir(os.path.join(p, DATASET))
               or any(d == p or d.startswith(p.rstrip(os.sep) + os.sep) for d in copies)
               for p in resolve(word, cwd))


def short_flag(args, letter):
    return any(re.match(rf"-[A-Za-z]*{letter}", a) for a in args)


def flag_values(args, flags):
    """The values given to these flags, in any spelling: -o x, -ox, -sSo x, --output x, --output=x."""
    found = []
    for arg, following in zip(args, [*args[1:], ""]):
        for flag in flags:
            if flag.startswith("--"):
                if arg == flag:
                    found.append(following)
                elif arg.startswith(flag + "="):
                    found.append(arg[len(flag) + 1:])
            elif m := re.match(rf"-[A-Za-z]*?{flag[1]}(.*)", arg, re.S):
                found.append(m.group(1) or following)
    return found


def writes(words, cwd):
    """Does one simple command, already split into words, change a protected path?"""
    piped = "xargs" in words
    while words and (words[0] in PREFIXES or re.match(r"\w+=", words[0])
                     or (piped and words[0].startswith("-"))):
        words = words[1:]
    if not words:
        return False
    name, args = os.path.basename(words[0]), words[1:]
    paths = [a for a in args if not a.startswith("-")]
    hit = any(is_protected(a, cwd) for a in paths)

    if name in ANY_ARG:
        return hit or (name in {"rm", "mv"} and any(holds_dataset(a, cwd) for a in paths))
    if name in LAST_ARG:
        if name == "rsync" and "--remove-source-files" in args and hit:
            return True
        if name == "rsync":
            paths = [a for before, a in zip(["", *args], args)
                     if not a.startswith("-") and before not in RSYNC_VALUE]
            targets = []   # its -t means "keep times"
        else:
            targets = flag_values(args, {"-t", "--target-directory"})
        return any(is_protected(t, cwd) for t in targets or paths[-1:])
    if name in {"sed", "gsed", "perl", "ruby"}:
        return hit and (short_flag(args, "i") or any(a.startswith("--in-place") for a in args))
    if name in {"awk", "gawk"}:
        return hit and "inplace" in args
    if name == "find":
        runs = [os.path.basename(args[i + 1]) for i, a in enumerate(args[:-1])
                if a in {"-exec", "-execdir", "-ok", "-okdir"}]
        changes = "-delete" in args or any(r in ANY_ARG | {"sed", "perl"} for r in runs)
        return hit and changes
    if name in OUTPUT_FLAG:
        flags = OUTPUT_FLAG[name]
        if name == "tar":
            if args and not args[0].startswith("-"):   # the old spelling: tar xzf a.tgz
                args = ["-" + args[0], *args[1:]]
            if not (short_flag(args, "x") or {"--extract", "--get"} & set(args)):
                return any(is_protected(v, cwd) for v in flag_values(args, {"-f", "--file"})) \
                    and not (short_flag(args, "t") or "--list" in args)
        return any(is_protected(v, cwd) for v in flag_values(args, flags)) or (
            name in {"tar", "unzip", "wget"} and is_protected(".", cwd))
    if name == "git":
        while len(args) > 1 and args[0] in {"-C", "-c"}:
            if args[0] == "-C":
                cwd = os.path.join(cwd, args[1])
            args = args[2:]
        if args[:1] == ["clean"]:   # -x also deletes ignored files, and .env is one
            return short_flag(args[1:], "[xX]") and not short_flag(args[1:], "n")
        if args[:1] == ["restore"] and (short_flag(args, "S") or "--staged" in args) \
                and not (short_flag(args, "W") or "--worktree" in args):
            return False            # only unstages
        return args[:1] != [] and args[0] in GIT_WRITES and any(
            is_protected(a, cwd) or holds_dataset(a, cwd) for a in args[1:] if not a.startswith("-"))
    return False


def code_writes(code, cwd):
    """Does inline Python, Node, Ruby or Perl write to a protected path, or to a name bound to one?"""
    if is_protected(".", cwd):
        return bool(CODE_WRITES.search(code))
    names = set()
    for line in re.split(r"[\n;]", code):
        if not (CODE_PATH.search(line) or any(re.search(rf"\b{n}\b", line) for n in names)):
            continue
        if CODE_WRITES.search(line):
            return True
        # A name bound to what was read (`rows = open(...).read()`) is data, not a path to write to.
        if re.search(r"read|load|open\(", CODE_PATH.sub("", line)):
            continue
        if m := re.search(r"(?:^|\bfor\s+|\bconst\s+|\blet\s+)\s*(\w+)\s*(?:=|\bin\b)", line):
            names.add(m.group(1))
    return False


def is_blocked(command, cwd, heredocs=()):
    heredocs = list(heredocs)

    def lift(match):
        """Swap a heredoc's body for its number, so each command finds its own, even when nested."""
        heredocs.append(match.group(4))
        return f"<<@{len(heredocs) - 1}@{match.group(3)}\n"

    script = HEREDOC.sub(lift, command)
    variables, words, bodies, redirect = {}, [], [], ""
    pipeline = []          # every word since the last ; && || or newline
    home, previous, outer = os.path.expanduser("~"), cwd, []   # outer: folders to return to after )

    def expand(word):
        return re.sub(r"\$\{?(\w+)\}?", lambda m: variables.get(m.group(1), m.group(0)), word)

    def finish():
        """Judge the command collected so far. `cd` and assignments carry on to the next one."""
        nonlocal cwd, previous, words, bodies
        done, words = words, []
        inputs, bodies = bodies, []
        if not done:
            return False
        for word in done:
            if m := re.match(r"(\w+)=(.*)", word, re.S):
                variables[m.group(1)] = m.group(2)
            else:
                break
        if done[0] == "for" and "in" in done:
            items = done[done.index("in") + 1:]
            variables[done[1]] = next((i for i in items if is_protected(i, cwd)), "")
        if done[0] in {"cd", "pushd"}:
            target = next((w for w in done[1:] if w == "-" or not w.startswith("-")), home)
            target = previous if target == "-" else os.path.expanduser(target)
            previous, cwd = cwd, os.path.normpath(os.path.join(cwd, target))
        if writes(done, cwd):
            return True
        # `find Dataset | xargs rm`: the path is in one command and the write in the next.
        if "xargs" in done and any(w in ANY_ARG | {"sed"} for w in done) \
                and any(is_protected(w, cwd) for w in pipeline):
            return True
        names = [os.path.basename(w) for w in done]
        if SHELLS & set(names[:3]):
            inner = inputs + [done[i + 1] for i, w in enumerate(done[:-1]) if re.match(r"-\w*c$", w)]
            if any(is_blocked(code, cwd, heredocs) for code in inner):
                return True
        if any(INTERPRETER.match(n) for n in names[:4]):
            if code_writes("\n".join(inputs + done), cwd):
                return True
        return False

    for token in TOKEN.finditer(script):
        text = token.group()
        if token.lastgroup == "redirect":
            redirect = text
        elif token.lastgroup == "end":
            redirect = ""
            blank = not words and not text.strip("\n")   # a line break right after a pipe
            if finish():
                return True
            if not blank and re.search(r"\|\||&&|;|\n|(?<!\|)&", text.rstrip("\n") or "\n"):
                pipeline = []
            for char in text:
                if char == "(":
                    outer.append(cwd)
                elif char == ")" and outer:
                    cwd = outer.pop()
        elif token.lastgroup == "word":
            if redirect == "<<" and (m := re.fullmatch(r"@(\d+)@", text)):
                bodies.append(heredocs[int(m.group(1))])
                redirect = ""
                continue
            word = expand(unquote(text))
            if not text.startswith("'"):   # "$(rm .env)" runs too
                for inner in re.findall(r"\$\((.*)\)|`([^`]*)`", word, re.S):
                    if is_blocked(inner[0] or inner[1], cwd, heredocs):
                        return True
            if ">" in redirect and is_protected(word, cwd):
                return True
            if not redirect:
                words.append(word)
                pipeline.append(word)
            redirect = ""
    return finish()


def main():
    call = json.load(sys.stdin)
    command = call.get("tool_input", {}).get("command", "")
    if is_blocked(command, call.get("cwd") or os.getcwd()):
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason":
                f"Blocked by .claude/hooks/protect_files.py: this command looks like it would change "
                f"{DATASET}/ or .env, which are read-only for agents (AGENTS.md). Reading them is "
                f"fine: if this only reads, write the output in a separate command. If the file "
                f"really must change, ask the user to do it.",
        }}))


if __name__ == "__main__":
    main()
