"""Work out what a shell command does with git, for guard-git.sh.

Usage: git_intent.py <cwd>  (the command arrives on stdin)

Prints one line per finding:
    push                 the command runs `git push`
    commit <dir>         the command runs `git commit` in <dir>
    unresolved <why>     it may commit but we can't tell where: the hook blocks

It fails closed: anything that looks like it could commit or push but
can't be parsed is reported, never silently passed. Runs on the system
python3 (3.9), so no 3.10+ syntax here.
"""

import os
import re
import shlex
import sys

OPERATORS = {";", "&&", "||", "|", "&", "(", ")", "\n"}
PREFIXES = {"env", "command", "builtin", "exec", "nice", "nohup", "time", "sudo"}
# git global options that take a separate value
GIT_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
LOOSE = re.compile(r"\bgit\b.*(?:^|[\s\"'])(commit|push)(?:[\s\"';&|)]|$)", re.S)


def has_unexpanded(token):
    return any(ch in token for ch in "$`*?")


def resolve(base, path):
    return os.path.normpath(os.path.join(base, os.path.expanduser(path)))


def segments(tokens):
    seg = []
    for tok in tokens:
        if tok in OPERATORS or (tok and set(tok) <= set(";&|()")):
            if seg:
                yield seg
            seg = []
        else:
            seg.append(tok)
    if seg:
        yield seg


def analyse(command, cwd):
    out = []
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()")
        lexer.whitespace_split = True
        lexer.commenters = ""
        tokens = list(lexer)
    except ValueError:
        m = LOOSE.search(command)
        if m:
            out.append("push" if m.group(1) == "push" else "unresolved the command could not be parsed")
        return out

    here = cwd
    for seg in segments(tokens):
        i = 0
        # skip VAR=value assignments and wrapper commands
        while i < len(seg) and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", seg[i]) or seg[i] in PREFIXES):
            i += 1
        if i >= len(seg):
            continue
        word = seg[i]

        if word == "cd":
            target = seg[i + 1] if i + 1 < len(seg) else "~"
            absolute = target.startswith(("/", "~"))
            known = (here is not None or absolute) and not has_unexpanded(target) and target != "-"
            here = resolve(here or "/", target) if known else None  # None: unknown from now on
            continue

        if os.path.basename(word) != "git":
            # e.g. `bash -c "git push"`, `xargs git commit`: look inside the text
            m = LOOSE.search(" ".join(seg))
            if m:
                out.append("push" if m.group(1) == "push" else "unresolved git commit is nested inside another command")
            continue

        # git [global options] <subcommand>
        git_dir = here
        j = i + 1
        while j < len(seg) and seg[j].startswith("-"):
            opt = seg[j]
            if opt in GIT_OPTS_WITH_VALUE:
                value = seg[j + 1] if j + 1 < len(seg) else ""
                if opt == "-C":
                    git_dir = None if (has_unexpanded(value) or git_dir is None) else resolve(git_dir, value)
                j += 2
            else:
                j += 1
        sub = seg[j] if j < len(seg) else ""
        if sub == "push":
            out.append("push")
        elif sub == "commit":
            if git_dir is None:
                out.append("unresolved the target directory uses a variable or `cd -`")
            else:
                out.append("commit " + git_dir)
    return out


if __name__ == "__main__":
    for line in analyse(sys.stdin.read(), sys.argv[1] if len(sys.argv) > 1 else os.getcwd()):
        print(line)
