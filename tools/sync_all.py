"""三端同步：GitHub 远端 ↔ 仓库克隆（本地端）↔ 使用的技能目录。

## 三个端

  ① GitHub 端      github.com/songgeluobo123/Skill_testcase（唯一事实来源）
  ② 本地端         仓库克隆目录（本脚本所在仓库，REPO_ROOT）
  ③ 使用端         ~/.workbuddy/skills/<name>/（WorkBuddy 实际加载的技能）

`sync_skill_to_repo.py` 只管 ②→③ 之外的一小段（本地技能→仓库克隆，单向、不删多余）；
本脚本把三端接成闭环：

  pull（①→②）→ 比对（②↔③）→ 同步（②↔③）→ 提交推送（②→①）→ 三端复核

## 用法

  python sync_all.py                      # 只看三端状态与差异（dry-run，安全）
  python sync_all.py --apply              # 同步 ②↔③（单边差异自动判断方向）
  python sync_all.py --apply --push       # 同步后把②的改动提交并推送到①（完整闭环）
  python sync_all.py --apply --push --message "fix: xxx"   # 自定义提交信息
  python sync_all.py --apply --direction repo2local --push # 拉取后以仓库为准，并推回（通常无改动可推）
  python sync_all.py --status-only        # 只打印三端状态，不做任何比对同步

## 方向与冲突

  auto（默认） 只有一边有差异 → 从有差异的一边同步
               两边都改过（内容不同 或 各有多余文件）→ 报冲突、退出码 1，不擅自覆盖
  repo2local   仓库全量覆盖技能目录（技能目录多余文件会删，删除前整目录备份）
  local2repo   技能目录全量覆盖仓库（仓库多余文件默认保留 KEEP_NAMES，--prune 才删）

## 安全

  · 覆盖技能目录前整目录备份到 ~/.workbuddy/skills_backup/<name>_<时间戳>/
  · 比对前把 CRLF 规范化为 LF——否则 Windows 上全是"假差异"
  · 推送用一次性 token URL（不写入 .git/config）；token 依次取 GH_TOKEN / GITHUB_TOKEN
    环境变量、或仓库上级工作区的 .workbuddy/github.txt
  · 同步后复核：GitHub HEAD == 克隆 HEAD，且 克隆与技能目录逐文件哈希一致

退出码：0 三端已对齐；1 存在冲突/未推送；2 参数或路径错误；3 脚本崩溃
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.environ.get("TC_REPO") or os.path.dirname(_HERE)
LOCAL_ROOT = os.environ.get("WB_SKILLS") or os.path.join(
    os.path.expanduser("~"), ".workbuddy", "skills")
BACKUP_ROOT = os.environ.get("WB_SKILLS_BACKUP") or os.path.join(
    os.path.expanduser("~"), ".workbuddy", "skills_backup")

SKILLS = ["testcase-generator", "test-case-sorter"]

IGNORE_DIRS = {"__pycache__", ".git"}
IGNORE_EXT = {".pyc", ".pyo"}
KEEP_NAMES = {"LICENSE", "LICENSE.md", ".gitattributes", ".gitignore"}


# ---------------------------------------------------------------- 工具
def git(*args, timeout=120):
    return subprocess.run(["git", "-C", REPO_ROOT, *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=timeout)


def walk(root):
    out = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in IGNORE_DIRS]
        for fn in fns:
            if os.path.splitext(fn)[1].lower() in IGNORE_EXT:
                continue
            p = os.path.join(dp, fn)
            out[os.path.relpath(p, root).replace("\\", "/")] = p
    return out


def content_hash(p):
    with open(p, "rb") as f:
        return hashlib.md5(f.read().replace(b"\r\n", b"\n")).hexdigest()


def compare(a_dir, b_dir):
    A, B = walk(a_dir), walk(b_dir)
    only_a = sorted(set(A) - set(B))
    only_b = sorted(set(B) - set(A))
    diff = sorted(k for k in set(A) & set(B) if content_hash(A[k]) != content_hash(B[k]))
    return A, B, only_a, only_b, diff


def backup_local(local_dir, name):
    ts = time.strftime("%Y%m%d_%H%M%S")
    dst = os.path.join(BACKUP_ROOT, f"{name}_{ts}")
    os.makedirs(BACKUP_ROOT, exist_ok=True)
    shutil.copytree(local_dir, dst)
    return dst


def copy_files(src_root, dst_root, rels):
    for rel in rels:
        sp, dp = os.path.join(src_root, rel), os.path.join(dst_root, rel)
        os.makedirs(os.path.dirname(dp), exist_ok=True)
        shutil.copy2(sp, dp)


def remove_files(root, rels):
    for rel in rels:
        p = os.path.join(root, rel)
        if os.path.exists(p):
            os.remove(p)
            d = os.path.dirname(p)
            while d and os.path.abspath(d) != os.path.abspath(root):
                try:
                    if not os.listdir(d):
                        os.rmdir(d)
                    else:
                        break
                except OSError:
                    break
                d = os.path.dirname(d)


def token():
    for k in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(k):
            return os.environ[k]
    cand = os.path.join(os.path.dirname(REPO_ROOT), ".workbuddy", "github.txt")
    if os.path.exists(cand):
        m = re.search(r"ghp_[A-Za-z0-9]+", open(cand, encoding="utf-8").read())
        if m:
            return m.group(0)
    return None


def remote_slug():
    r = git("remote", "get-url", "origin")
    url = (r.stdout or "").strip()
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?$", url)
    return m.group(1) if m else None


# ---------------------------------------------------------------- 三端状态
def status_block(verbose=True):
    """返回 (三端是否对齐, 待推送提交数, 技能目录差异数)。"""
    print("\n=== 三端状态 ===")

    # ① GitHub
    # fetch 走代理容易 502（schannel/connect tunnel）；fetch 失败时本地 origin/main 会停在旧值，
    # 把刚推送成功的提交误报成「落后/待推送」。用 ls-remote 兜底：它同样走网络但更轻，
    # 且拿到的是远端真实 HEAD —— 比陈旧 ref 可信。
    head = git("rev-parse", "HEAD").stdout.strip()
    head7 = head[:7]
    msg = git("log", "-1", "--format=%s").stdout.strip()
    fetch_ok = git("fetch", "origin", "-q").returncode == 0
    ls = git("ls-remote", "origin", "main")
    for _i in range(2):                      # 代理抖动：ls-remote 失败再试两次
        if ls.returncode == 0 and ls.stdout.strip():
            break
        time.sleep(2)
        ls = git("ls-remote", "origin", "main")
    remote_full = ls.stdout.split()[0].strip() if (ls.returncode == 0 and ls.stdout.strip()) else ""

    if fetch_ok and remote_full:
        behind = git("rev-list", "--count", "HEAD..origin/main").stdout.strip() or "?"
        ahead = git("rev-list", "--count", "origin/main..HEAD").stdout.strip() or "?"
    elif remote_full:
        # fetch 失败：只能比 sha，算不出精确 ahead/behind
        behind = ahead = "0" if remote_full == head else "?"
    else:
        behind = ahead = "?"

    remote = remote_full[:7] if remote_full else "?"
    if not fetch_ok and remote_full:
        note = "（fetch 失败，远端值来自 ls-remote）"
    elif not fetch_ok:
        note = "（fetch 且 ls-remote 均失败，远端状态未知）"
    else:
        note = ""

    # ② 本地端（克隆）
    dirty = len([x for x in git("status", "--porcelain").stdout.splitlines() if x.strip()])

    print(f"  ① GitHub      {remote}{note}")
    print(f"  ② 本地克隆    {head7}  {msg[:48]}")
    print(f"     落后 {behind} / 待推送 {ahead} / 未提交 {dirty} 个文件")

    # ③ 使用端
    diffs_total = 0
    for name in SKILLS:
        ld, rd = os.path.join(LOCAL_ROOT, name), os.path.join(REPO_ROOT, name)
        if not (os.path.isdir(ld) and os.path.isdir(rd)):
            print(f"  ③ 技能 {name}: 目录缺失")
            diffs_total += 1
            continue
        L, R, only_l, only_r, diff = compare(ld, rd)
        n = len(only_l) + len(only_r) + len(diff)
        diffs_total += n
        tag = "完全一致 ✓" if n == 0 else f"差异 {n}（仅技能{len(only_l)}/仅克隆{len(only_r)}/内容{len(diff)}）"
        print(f"  ③ 技能 {name}: {len(L)} 文件  {tag}")
        if verbose and n:
            if only_l:
                print(f"      仅技能目录有: {only_l[:5]}")
            if only_r:
                print(f"      仅克隆有: {only_r[:5]}")
            if diff:
                print(f"      内容不同: {diff[:5]}")

    # 远端与本地同 sha 即视为无落后/待推送（fetch 失败场景也成立）
    same = bool(remote_full) and remote_full == head
    if same:
        behind = ahead = "0"
    aligned = (diffs_total == 0 and behind == "0" and str(ahead) == "0" and dirty == 0)
    try:
        ahead_n = int(ahead) if ahead.isdigit() else 0
    except Exception:
        ahead_n = 0
    return aligned, ahead_n, diffs_total


# ---------------------------------------------------------------- 推送
def commit_and_push(message=None):
    """把②的改动提交并推到①。返回 (状态, 说明)。"""
    slug = remote_slug()
    if not slug:
        return "error", "无法解析 origin（不是 GitHub 仓库？）"

    git("add", "-A")
    staged = git("diff", "--cached", "--quiet").returncode != 0
    if staged:
        m = message or f"{time.strftime('%Y-%m-%d %H:%M:%S')} chore: 三端同步（{', '.join(SKILLS)}）"
        c = git("commit", "-m", m)
        if c.returncode != 0:
            return "error", f"commit 失败：{(c.stderr or c.stdout).strip()[:200]}"
        print(f"  [commit] {m}")

    ahead = int(git("rev-list", "--count", "origin/main..HEAD").stdout.strip() or 0)
    if ahead == 0:
        return "noop", "无待推送提交"

    tok = token()
    url = (f"https://x-access-token:{tok}@github.com/{slug}.git" if tok
           else f"https://github.com/{slug}.git")
    for attempt in (1, 2, 3):                      # 代理抖动重试
        r = git("push", url, "HEAD:main", timeout=180)
        if r.returncode == 0:
            return "ok", f"已推送 {ahead} 个提交 → GitHub"
        err = (r.stderr or r.stdout).strip().splitlines()
        print(f"  [push] 第 {attempt} 次失败：{err[-1][:140] if err else '未知'}")
        time.sleep(2)
    return "error", "push 连续 3 次失败（代理抖动？检查网络后重跑）"


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser(description="三端同步：GitHub ↔ 仓库克隆 ↔ 使用中的技能目录")
    ap.add_argument("--apply", action="store_true", help="真正同步②↔③（默认 dry-run）")
    ap.add_argument("--push", action="store_true", help="同步后把②的改动提交并推送到①")
    ap.add_argument("--message", "-m", help="自定义提交信息（配合 --push）")
    ap.add_argument("--direction", choices=["auto", "repo2local", "local2repo"], default="auto")
    ap.add_argument("--no-pull", action="store_true", help="跳过 git pull")
    ap.add_argument("--prune", action="store_true", help="local2repo 时删除仓库多余文件")
    ap.add_argument("--status-only", action="store_true", help="只打印三端状态")
    args = ap.parse_args()

    if not os.path.isdir(REPO_ROOT):
        print(f"[错误] 仓库目录不存在: {REPO_ROOT}", file=sys.stderr)
        return 2

    if args.status_only:
        aligned, _, _ = status_block()
        print("\n结论：" + ("三端已对齐 ✓" if aligned else "存在差异，见上"))
        return 0 if aligned else 1

    # ① → ②
    if not args.no_pull:
        r = git("pull", "--ff-only")
        tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
        print(f"[pull ①→②] {'成功' if r.returncode == 0 else f'失败({r.returncode})'}："
              f"{tail[-1][:120] if tail else '已是最新'}")
        if r.returncode != 0:
            print("             （继续按本地现状比对；pull 冲突需先手动处理）")

    # ② ↔ ③
    conflicts, synced, clean = [], [], []
    for name in SKILLS:
        local_dir = os.path.join(LOCAL_ROOT, name)
        repo_dir = os.path.join(REPO_ROOT, name)
        if not (os.path.isdir(local_dir) and os.path.isdir(repo_dir)):
            print(f"\n== {name}: 跳过（技能目录或克隆目录不存在）")
            continue

        L, R, only_l, only_r, diff = compare(local_dir, repo_dir)
        print(f"\n== {name}: 技能目录 {len(L)} / 克隆 {len(R)}")
        if not (only_l or only_r or diff):
            print("   完全一致 ✓")
            clean.append(name)
            continue
        if only_l:
            print(f"   仅技能目录有 {len(only_l)}: {only_l[:5]}")
        if only_r:
            print(f"   仅克隆有 {len(only_r)}: {only_r[:5]}")
        if diff:
            print(f"   内容不同 {len(diff)}: {diff[:5]}")

        direction = args.direction
        if direction == "auto":
            if diff or (only_l and only_r):
                conflicts.append(name)
                print("   ⚠ 两边都有改动 → 不自动覆盖。人工定方向："
                      "\n     --direction repo2local（以仓库为准） / --direction local2repo（以技能目录为准）")
                continue
            direction = "repo2local" if only_r else "local2repo"

        if not args.apply:
            print(f"   [dry-run] 建议方向 {direction}，加 --apply 执行")
            continue

        if direction == "repo2local":
            print(f"   已备份 → {backup_local(local_dir, name)}")
            copy_files(repo_dir, local_dir, sorted(set(R)))
            remove_files(local_dir, [k for k in only_l])
            print(f"   克隆 → 技能目录：复制 {len(R)} / 删除多余 {len(only_l)}")
        else:
            copy_files(local_dir, repo_dir, sorted(set(L)))
            extra = [k for k in only_r if os.path.basename(k) not in KEEP_NAMES]
            if extra and args.prune:
                remove_files(repo_dir, extra)
                print(f"   技能目录 → 克隆：复制 {len(L)} / 删除多余 {len(extra)}（--prune）")
            else:
                print(f"   技能目录 → 克隆：复制 {len(L)}"
                      + (f"；克隆多余 {len(extra)} 未删（加 --prune）" if extra else ""))

        _L, _R, _ol, _or, _d = compare(local_dir, repo_dir)
        if direction == "local2repo":
            _or = [k for k in _or if os.path.basename(k) not in KEEP_NAMES]
        if _ol or _or or _d:
            print(f"   ⚠ 复核仍有差异：{len(_ol)}/{len(_or)}/{len(_d)}")
            conflicts.append(name)
        else:
            print("   复核：零差异 ✓")
            synced.append(name)

    # ② → ①
    push_result = None
    if args.push:
        if conflicts:
            print("\n[push] 跳过：先解决上面的冲突")
        else:
            print("\n[push ②→①]")
            push_result = commit_and_push(args.message)
            print(f"  {push_result[1]}")

    # 三端复核
    print("\n" + "=" * 48)
    aligned, ahead, ndiff = status_block(verbose=False)
    if clean:
        print(f"\n已一致: {', '.join(clean)}")
    if synced:
        print(f"已同步: {', '.join(synced)}")
    if conflicts:
        print(f"待处理: {', '.join(conflicts)}")
    if push_result and push_result[0] == "error":
        print(f"推送失败: {push_result[1]}")

    ok = (not conflicts) and ndiff == 0 and aligned
    print("\n结论：" + ("三端已对齐（GitHub = 克隆 = 技能目录）✓" if ok else
                       "尚未完全对齐，见上方明细"))
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        print("\n[内部错误] sync_all.py 自身崩溃（exit 3），不是数据问题。", file=sys.stderr)
        traceback.print_exc()
        sys.exit(3)
