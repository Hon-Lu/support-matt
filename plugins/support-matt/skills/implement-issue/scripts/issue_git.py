#!/usr/bin/env python3
"""在 issue 的 worktree 上維持一票一個 commit，並把驗收核對寫回 ticket。

squash     把開工點之後的草稿 commit 壓成一個票級 commit。
fold       把 worktree 裡未提交的修正（或新的 commit message）折回某個已提交的票級 commit，
           之後的票級 commit 依序重建。
writeback  依核對紀錄勾選 ticket 的驗收條件，並寫入或就地更新「驗收核對」段落。

squash 與 fold 預設只預演，加上 --apply 才寫入；只處理還沒 push 的 commit。
stdout 只印一行 JSON。
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

COMMIT_SUBJECT = re.compile(r"^(feat|fix|refactor|chore|test|docs): \S")
CHECKBOX = re.compile(r"^- \[[ xX]\] ")
RECORD_HEADING = "## 驗收核對"
CHECKED_PREFIX = "勾選："


class Stop(Exception):
    def __init__(self, status, **fields):
        super().__init__(status)
        self.fields = {"status": status, **fields}


def git(cwd, *args, check=True, env=None):
    result = subprocess.run(
        ["git", "-C", cwd, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, **env} if env else None,
    )
    if check and result.returncode != 0:
        raise Stop("git_failed", command="git " + " ".join(args), stderr=result.stderr.strip())
    return result


def out(cwd, *args):
    return git(cwd, *args).stdout.strip()


def lines_of(text):
    return [line for line in text.splitlines() if line.strip()]


def read_message(path):
    with open(path, encoding="utf-8-sig") as handle:
        message = handle.read().replace("\r\n", "\n").strip()
    if not message:
        raise Stop("bad_message", message="commit message 是空的")
    subject = message.splitlines()[0]
    if not COMMIT_SUBJECT.match(subject):
        raise Stop("bad_message", message="標題須以 feat／fix／refactor／chore／test／docs 加上「: 」開頭", subject=subject)
    return message, subject


def commit_with_message(cwd, message, *extra):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
        handle.write(message + "\n")
        path = handle.name
    try:
        # whitespace 只整理空白，不像預設的 strip 會把 # 開頭的行當註解刪掉。
        git(cwd, "commit", "--cleanup=whitespace", "-F", path, *extra)
    finally:
        os.remove(path)


def resolve(cwd, rev):
    result = git(cwd, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", check=False)
    if result.returncode != 0:
        raise Stop("bad_revision", message=f"找不到 commit：{rev}")
    return result.stdout.strip()


def require_ancestor(cwd, ancestor, head):
    if git(cwd, "merge-base", "--is-ancestor", ancestor, head, check=False).returncode != 0:
        raise Stop("not_ancestor", message=f"{ancestor[:9]} 不在目前分支的歷史上")


def require_unpushed(cwd, since):
    """since..HEAD 的 commit 都不能出現在任何遠端分支上。"""
    total = lines_of(out(cwd, "rev-list", f"{since}..HEAD"))
    local_only = set(lines_of(out(cwd, "rev-list", f"{since}..HEAD", "--not", "--remotes")))
    pushed = [commit[:9] for commit in total if commit not in local_only]
    if pushed:
        raise Stop("already_pushed", message="有 commit 已經 push，不能改寫", commits=pushed)
    return total


def subjects(cwd, revs):
    return [{"commit": rev[:9], "subject": out(cwd, "log", "-1", "--format=%s", rev)} for rev in revs]


def squash(args):
    message, subject = read_message(args.message_file)
    cwd = args.worktree
    changes = lines_of(git(cwd, "status", "--porcelain").stdout)
    if changes:
        raise Stop("dirty_worktree", message="worktree 還有未提交的變更", files=changes)

    head = resolve(cwd, "HEAD")
    base = resolve(cwd, args.base)
    require_ancestor(cwd, base, head)
    commits = require_unpushed(cwd, base)
    if not commits:
        raise Stop("nothing_to_squash", message="開工點之後沒有 commit")
    if out(cwd, "rev-parse", f"{head}^{{tree}}") == out(cwd, "rev-parse", f"{base}^{{tree}}"):
        raise Stop("empty_diff", message="開工點之後的 commit 合起來沒有任何變化")

    stat = git(cwd, "diff", "--stat", base, head).stdout.rstrip()
    drafts = subjects(cwd, reversed(commits))
    if not args.apply:
        return {"status": "preview", "subject": subject, "drafts": drafts, "stat": stat}

    git(cwd, "reset", "--soft", base)
    commit_with_message(cwd, message)
    commit = resolve(cwd, "HEAD")
    if out(cwd, "rev-parse", f"{commit}^{{tree}}") != out(cwd, "rev-parse", f"{head}^{{tree}}"):
        raise Stop("tree_mismatch", message="壓縮後的內容與壓縮前不同，請檢查；壓縮前的 HEAD 見 previous_head", commit=commit, previous_head=head)
    return {"status": "squashed", "commit": commit, "subject": subject, "previous_head": head, "drafts": drafts}


def fold(args):
    cwd = args.worktree
    head = resolve(cwd, "HEAD")
    target = resolve(cwd, args.target)
    require_ancestor(cwd, target, head)
    parents = out(cwd, "rev-list", "--parents", "-n", "1", target).split()[1:]
    if len(parents) != 1:
        raise Stop("unsupported_target", message="只支援有單一 parent 的票級 commit")
    parent = parents[0]
    rewritten_before = list(reversed(require_unpushed(cwd, parent)))

    changes = lines_of(git(cwd, "status", "--porcelain").stdout)
    message = read_message(args.message_file)[0] if args.message_file else None
    if not changes and message is None:
        raise Stop("nothing_to_fold", message="worktree 沒有修正，也沒有指定新的 commit message")
    target_subject = out(cwd, "log", "-1", "--format=%s", target)
    stat = git(cwd, "diff", "--stat", "HEAD").stdout.rstrip()
    untracked = lines_of(git(cwd, "ls-files", "--others", "--exclude-standard").stdout)

    if not args.apply:
        return {
            "status": "preview",
            "target": {"commit": target[:9], "subject": target_subject},
            "changes": changes,
            "stat": stat,
            "untracked": untracked,
            "new_subject": message.splitlines()[0] if message else None,
            "will_rewrite": subjects(cwd, rewritten_before),
        }

    if untracked and not args.include_untracked:
        raise Stop("untracked_files", message="worktree 有未追蹤的檔案；確認都屬於本次修正後加上 --include-untracked，否則先刪除", files=untracked)
    git(cwd, "add", "-A")
    if message is None:
        commit_with_message(cwd, f"fixup! {target}")
    else:
        commit_with_message(cwd, f"amend! {target}\n\n{message}", "--allow-empty")
    fix_tree = out(cwd, "rev-parse", "HEAD^{tree}")

    rebase = git(
        cwd,
        "-c", "sequence.editor=true",
        "rebase", "--interactive", "--autosquash", "--keep-empty", parent,
        check=False,
        env={"GIT_EDITOR": "true"},
    )
    if rebase.returncode != 0:
        conflicted = lines_of(git(cwd, "diff", "--name-only", "--diff-filter=U").stdout)
        git(cwd, "rebase", "--abort", check=False)
        git(cwd, "reset", "--soft", head)
        git(cwd, "reset", "--quiet")
        raise Stop("conflict", message="修正和後面的票衝突，已還原成折入前的狀態，修正仍留在 worktree", files=conflicted, stderr=rebase.stderr.strip())

    new_head = resolve(cwd, "HEAD")
    if out(cwd, "rev-parse", f"{new_head}^{{tree}}") != fix_tree:
        raise Stop("tree_mismatch", message="折入後的內容與預期不同，請檢查；折入前的 HEAD 見 previous_head", previous_head=head)
    rewritten_after = list(reversed(lines_of(out(cwd, "rev-list", f"{parent}..HEAD"))))
    if len(rewritten_after) != len(rewritten_before):
        raise Stop("count_mismatch", message="折入後的 commit 數量與折入前不同，請檢查", previous_head=head)
    rewritten = [
        {"old": old[:9], "new": new[:9], "subject": out(cwd, "log", "-1", "--format=%s", new)}
        for old, new in zip(rewritten_before, rewritten_after)
    ]
    return {"status": "folded", "previous_head": head, "rewritten": rewritten}


def read_record(path):
    with open(path, encoding="utf-8-sig") as handle:
        lines = handle.read().replace("\r\n", "\n").strip().split("\n")
    if not lines[0].startswith(CHECKED_PREFIX):
        raise Stop("bad_record", message=f"核對紀錄第一行須為「{CHECKED_PREFIX}1, 2, 4」或「{CHECKED_PREFIX}無」")
    value = lines[0][len(CHECKED_PREFIX):].strip()
    checked = set()
    if value != "無":
        for item in re.split(r"[,、，\s]+", value):
            if not item.isdigit():
                raise Stop("bad_record", message=f"勾選項目須為數字：{item}")
            checked.add(int(item))
    section = [line.rstrip() for line in lines[1:]]
    while section and not section[0]:
        section.pop(0)
    if not section or not section[0].startswith(RECORD_HEADING):
        raise Stop("bad_record", message=f"勾選行之後須接「{RECORD_HEADING}（YYYY-MM-DD）」段落")
    return checked, section


def find_section(lines):
    """回傳既有「驗收核對」段落的 (起, 迄)；沒有時回傳 None。"""
    for start, line in enumerate(lines):
        if line.startswith(RECORD_HEADING):
            end = start + 1
            while end < len(lines) and not lines[end].startswith("## "):
                end += 1
            return start, end
    return None


def writeback(args):
    checked, section = read_record(args.record)
    commit = out(args.repo, "log", "-1", "--format=%h %s", args.commit)

    with open(args.ticket, "rb") as handle:
        raw = handle.read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")

    existing = find_section(lines)
    if existing:
        start, end = existing
        lines = lines[:start] + lines[end:]
    else:
        start = None

    boxes = [index for index, line in enumerate(lines) if CHECKBOX.match(line)]
    out_of_range = sorted(number for number in checked if not 1 <= number <= len(boxes))
    if out_of_range:
        raise Stop("bad_record", message=f"ticket 只有 {len(boxes)} 條頂層驗收條件", out_of_range=out_of_range)
    for number, index in enumerate(boxes, start=1):
        mark = "x" if number in checked else " "
        lines[index] = f"- [{mark}] " + lines[index][6:]

    block = section + ["", f"交付 commit：`{commit}`", ""]
    if start is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += [""] + block
    else:
        lines[start:start] = block

    content = newline.join(lines).rstrip("\r\n") + newline
    with open(args.ticket, "wb") as handle:
        handle.write((b"\xef\xbb\xbf" if bom else b"") + content.encode("utf-8"))
    return {
        "status": "written",
        "ticket": args.ticket,
        "checked": sorted(checked),
        "criteria": len(boxes),
        "commit": commit,
        "replaced": existing is not None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    squash_parser = sub.add_parser("squash", help="把開工點之後的草稿 commit 壓成一個票級 commit")
    squash_parser.add_argument("--worktree", required=True, help="issue 的 worktree 路徑，須已無未提交變更")
    squash_parser.add_argument("--base", required=True, help="這張票的開工點")
    squash_parser.add_argument("--message-file", required=True, help="票級 commit 的完整 message")
    squash_parser.add_argument("--apply", action="store_true", help="實際寫入；省略時只預演")

    fold_parser = sub.add_parser("fold", help="把修正折回已提交的票級 commit")
    fold_parser.add_argument("--worktree", required=True, help="issue 的 worktree 路徑，修正以未提交變更的形式留在這裡")
    fold_parser.add_argument("--target", required=True, help="要折入的票級 commit")
    fold_parser.add_argument("--message-file", help="新的完整 commit message；省略時沿用原本的")
    fold_parser.add_argument("--include-untracked", action="store_true", help="把未追蹤的檔案一併折入；確認都屬於本次修正才加")
    fold_parser.add_argument("--apply", action="store_true", help="實際寫入；省略時只預演")

    writeback_parser = sub.add_parser("writeback", help="把驗收核對寫回 ticket")
    writeback_parser.add_argument("--repo", required=True, help="能看到票級 commit 的 git 目錄（worktree 或主 checkout）")
    writeback_parser.add_argument("--ticket", required=True, help="主 checkout 內的 ticket 檔案")
    writeback_parser.add_argument("--record", required=True, help="worker 產出的核對紀錄")
    writeback_parser.add_argument("--commit", required=True, help="票級 commit")

    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        result = {"squash": squash, "fold": fold, "writeback": writeback}[args.command](args)
        code = 0
    except Stop as stop:
        result, code = stop.fields, 1
    print(json.dumps(result, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
