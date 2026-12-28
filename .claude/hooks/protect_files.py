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
OUTPUT_FLAG = {"curl": {"-o", "--output", "--output-dir"}, "wget": {"-O", "-P"},
               "sort": {"-o", "--output"}, "unzip": {"-d"}, "tar": {"-C", "--directory"}}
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
    """True for a folder above the dataset: deleting or moving it takes the dataset along."""
    return any(os.path.isdir(os.path.join(p, DATASET)) for p in resolve(word, cwd))


def short_flag(args, letter):
    return any(re.match(rf"-[A-Za-z]*{letter}", a) for a in args)


def writes(words, cwd):
    """Does one simple command, already split into words, change a protected path?"""
    piped = "xargs" in words
    while words and (words[0] in PREFIXES or re.match(r"\w+=", words[0])
                     or (piped and words[0].startswith("-"))):
        words = words[1:]
    if not words:
        return False
    name, args = os.path.basename(words[0]), words[1:]
    paths = [a for a in args if not a.startswith("-") or "=" in a]
    hit = any(is_protected(a, cwd) for a in paths)

    if name in ANY_ARG:
        return hit or (name in {"rm", "mv"} and any(holds_dataset(a, cwd) for a in paths))
    if name in LAST_ARG:
        if name == "rsync" and "--remove-source-files" in args and hit:
            return True
        target = next((args[i + 1] for i, a in enumerate(args[:-1]) if a == "-t"), None)
        return bool(paths) and is_protected(target or paths[-1], cwd)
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
        if name == "tar" and not (short_flag(args[:1], "x") or args[:1] and "x" in args[0]
                                  or "--extract" in args):
            return False
        return any(a in OUTPUT_FLAG[name] and is_protected(args[i + 1], cwd)
                   for i, a in enumerate(args[:-1])) or (
            name in {"tar", "unzip", "wget"} and is_protected(".", cwd))
    if name == "git":
        while len(args) > 1 and args[0] in {"-C", "-c"}:
            if args[0] == "-C":
                cwd = os.path.join(cwd, args[1])
            args = args[2:]
        if args[:1] == ["clean"]:   # -x also deletes ignored files, and .env is one
            return short_flag(args[1:], "[xX]") and not short_flag(args[1:], "n")
        return args[:1] != [] and args[0] in GIT_WRITES and any(is_protected(a, cwd) for a in args[1:])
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
        if m := re.search(r"(?:^|\bfor\s+|\bconst\s+|\blet\s+)\s*(\w+)\s*(?:=|\bin\b)", line):
            names.add(m.group(1))
    return False


def is_blocked(command, cwd):
    heredocs = iter([m.group(4) for m in HEREDOC.finditer(command)])
    script = HEREDOC.sub(lambda m: "<<" + m.group(3) + "\n", command)
    variables, words, bodies, redirect = {}, [], [], False
    everything = []

    def expand(word):
        return re.sub(r"\$\{?(\w+)\}?", lambda m: variables.get(m.group(1), m.group(0)), word)

    def finish():
        """Judge the command collected so far. `cd` and assignments carry on to the next one."""
        nonlocal cwd, words, bodies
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
        if done[0] in {"cd", "pushd"} and len(done) > 1:
            cwd = os.path.normpath(os.path.join(cwd, os.path.expanduser(done[-1])))
        if writes(done, cwd):
            return True
        # `find Dataset | xargs rm`: the path is in one command and the write in the next.
        if "xargs" in done and any(w in ANY_ARG | {"sed"} for w in done) \
                and any(is_protected(w, cwd) for w in everything):
            return True
        names = [os.path.basename(w) for w in done]
        if SHELLS & set(names[:3]):
            inner = inputs + [done[i + 1] for i, w in enumerate(done[:-1]) if re.match(r"-\w*c$", w)]
            if any(is_blocked(code, cwd) for code in inner):
                return True
        if any(INTERPRETER.match(n) for n in names[:4]):
            if code_writes("\n".join(inputs + done), cwd):
                return True
        return False

    for token in TOKEN.finditer(script):
        text = token.group()
        if token.lastgroup == "redirect":
            redirect = ">" in text
            if text == "<<":
                bodies.append(next(heredocs, ""))
        elif token.lastgroup == "end":
            redirect = False
            if finish():
                return True
        elif token.lastgroup == "word":
            word = expand(unquote(text))
            if not text.startswith("'"):   # "$(rm .env)" runs too
                for inner in re.findall(r"\$\((.*)\)|`([^`]*)`", word, re.S):
                    if is_blocked(inner[0] or inner[1], cwd):
                        return True
            if redirect and is_protected(word, cwd):
                return True
            if not redirect:
                words.append(word)
                everything.append(word)
            redirect = False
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
