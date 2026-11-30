"""本地技能目录 ↔ Skills 仓库：全量双向同步（含 git pull）。

## 为什么有这个脚本

`sync_skill_to_repo.py` 只做「本地 → 仓库」单向，且默认不删仓库多余文件。
但真实工作流是双向的：

  在别的机器/别处改了仓库  →  pull 之后必须把**全量内容**同步到本地技能目录
  在本地改了技能            →  同步到仓库并推送

漏掉任何一边，都会出现「本地技能是最新的、GitHub 上是旧的」或反过来。
本脚本把「pull → 比对 → 按方向全量同步 → 校验零差异」做成一条命令。

## 用法

  python sync_all.py                    # dry-run：只看差异与建议方向
  python sync_all.py --apply            # auto：单边有差异时自动同步
  python sync_all.py --apply --direction repo2local   # 拉取后强制以仓库为准
  python sync_all.py --apply --direction local2repo --prune
  python sync_all.py --apply --no-pull  # 跳过 git pull（离线/已知已同步）

## 方向与冲突

  auto（默认）：只有一边有差异 → 从有差异的一边同步；
                两边都改过（内容不同 或 各有多余文件）→ **报冲突，退出码 1**，不擅自覆盖。
  repo2local  ：仓库全量覆盖本地（本地多余文件会删，删除前整目录备份）
  local2repo  ：本地全量覆盖仓库（仓库多余文件默认保留 KEEP_NAMES，--prune 才删）

## 安全

  · 任何覆盖本地技能目录的操作前，先整目录备份到 ~/.workbuddy/skills_backup/<name>_<时间戳>/
  · 行尾统一：比对时把 CRLF 规范化为 LF——否则 Windows 上会全是"假差异"
  · 同步后自动复核，要求文件集合与内容哈希双向零差异

退出码：0 已一致/同步成功；1 存在冲突未处理；2 参数或路径错误；3 脚本崩溃
"""
import argparse
import hashlib
import os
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
# 仓库侧独有且正常（本地技能目录可以没有），local2repo 时永不删除
KEEP_NAMES = {"LICENSE", "LICENSE.md", ".gitattributes", ".gitignore"}


def walk(root):
    out = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in IGNORE_DIRS]
        for fn in fns:
            if os.path.splitext(fn)[1].lower() in IGNORE_EXT:
                continue
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root).replace("\\", "/")
            out[rel] = p
    return out


def content_hash(p):
    """规范化行尾后取哈希：Windows 上 CRLF 差异会伪装成内容改动。"""
    with open(p, "rb") as f:
        return hashlib.md5(f.read().replace(b"\r\n", b"\n")).hexdigest()


def compare(local_dir, repo_dir):
    L, R = walk(local_dir), walk(repo_dir)
    only_l = sorted(set(L) - set(R))
    only_r = sorted(set(R) - set(L))
    diff = sorted(k for k in set(L) & set(R) if content_hash(L[k]) != content_hash(R[k]))
    return L, R, only_l, only_r, diff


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
            # 清掉空目录（不清理 .git）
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


def git_pull():
    r = subprocess.run(["git", "-C", REPO_ROOT, "pull", "--ff-only"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout + r.stderr).strip()


def main():
    ap = argparse.ArgumentParser(description="本地技能目录 ↔ Skills 仓库 全量双向同步")
    ap.add_argument("--apply", action="store_true", help="真正写入（默认 dry-run）")
    ap.add_argument("--direction", choices=["auto", "repo2local", "local2repo"],
                    default="auto", help="同步方向（默认 auto：单边差异自动判断）")
    ap.add_argument("--no-pull", action="store_true", help="跳过 git pull")
    ap.add_argument("--prune", action="store_true",
                    help="local2repo 时删除仓库多余文件（KEEP_NAMES 永不删）")
    args = ap.parse_args()

    if not os.path.isdir(REPO_ROOT):
        print(f"[错误] 仓库目录不存在: {REPO_ROOT}", file=sys.stderr)
        return 2
    if not os.path.isdir(LOCAL_ROOT):
        print(f"[错误] 本地技能目录不存在: {LOCAL_ROOT}", file=sys.stderr)
        return 2

    if not args.no_pull:
        code, out = git_pull()
        print(f"[git pull] {'成功' if code == 0 else f'失败({code})'}：{out.splitlines()[-1] if out else '已是最新'}")
        if code != 0:
            print("          （继续按本地现状比对；需要最新仓库内容时先手动处理 pull 冲突）")

    conflicts, synced, clean = [], [], []
    for name in SKILLS:
        local_dir = os.path.join(LOCAL_ROOT, name)
        repo_dir = os.path.join(REPO_ROOT, name)
        if not os.path.isdir(local_dir) or not os.path.isdir(repo_dir):
            print(f"\n== {name}: 跳过（本地或仓库目录不存在）")
            continue

        L, R, only_l, only_r, diff = compare(local_dir, repo_dir)
        print(f"\n== {name}: 本地 {len(L)} / 仓库 {len(R)} 个文件")
        if not (only_l or only_r or diff):
            print("   完全一致 ✓（行尾规范化后逐文件哈希相同）")
            clean.append(name)
            continue

        if only_l:
            print(f"   仅本地有 {len(only_l)}: {only_l[:6]}{'…' if len(only_l) > 6 else ''}")
        if only_r:
            print(f"   仅仓库有 {len(only_r)}: {only_r[:6]}{'…' if len(only_r) > 6 else ''}")
        if diff:
            print(f"   内容不同 {len(diff)}: {diff[:6]}{'…' if len(diff) > 6 else ''}")

        # 方向判定
        direction = args.direction
        if direction == "auto":
            two_sided = bool(diff) or (bool(only_l) and bool(only_r))
            if two_sided:
                conflicts.append(name)
                print("   ⚠ 两边都有改动（内容冲突或各有多余文件）→ 不自动覆盖，需人工定方向："
                      "\n     python sync_all.py --apply --direction repo2local   # 以仓库为准"
                      "\n     python sync_all.py --apply --direction local2repo   # 以本地为准")
                continue
            direction = "repo2local" if only_r else "local2repo"

        if not args.apply:
            print(f"   [dry-run] 建议方向 {direction}，加 --apply 执行")
            continue

        # 执行
        if direction == "repo2local":
            bak = backup_local(local_dir, name)
            print(f"   已备份本地 → {bak}")
            copy_files(repo_dir, local_dir, sorted(set(R)))      # 仓库有的全部复制（含 LICENSE）
            remove_files(local_dir, [k for k in only_l])          # 本地多余删除
            print(f"   仓库 → 本地：复制 {len(R)} / 删除多余 {len(only_l)}")
        else:
            copy_files(local_dir, repo_dir, sorted(set(L)))
            extra = [k for k in only_r if os.path.basename(k) not in KEEP_NAMES]
            if extra and args.prune:
                remove_files(repo_dir, extra)
                print(f"   本地 → 仓库：复制 {len(L)} / 删除多余 {len(extra)}（--prune）")
            elif extra:
                print(f"   本地 → 仓库：复制 {len(L)}；仓库多余 {len(extra)} 未删（加 --prune 才删）")
            else:
                print(f"   本地 → 仓库：复制 {len(L)}")

        # 复核
        _L, _R, _ol, _or_, _d = compare(local_dir, repo_dir)
        if direction == "local2repo":
            _or_ = [k for k in _or_ if os.path.basename(k) not in KEEP_NAMES]
        if _ol or _or_ or _d:
            print(f"   ⚠ 复核仍有差异：仅本地{len(_ol)} / 仅仓库{len(_or_)} / 内容{len(_d)}")
            conflicts.append(name)
        else:
            print("   复核：双向零差异 ✓")
            synced.append(name)

    print("\n" + "=" * 46)
    if clean:
        print(f"已一致: {', '.join(clean)}")
    if synced:
        print(f"已同步: {', '.join(synced)}")
    if conflicts:
        print(f"待处理: {', '.join(conflicts)}（见上方冲突明细）")
        return 1
    if not args.apply and (synced or []):
        print("（以上为 dry-run，未写入）")
    print("结论：本地技能目录与仓库已全量对齐" if not conflicts else "结论：存在未处理差异")
    return 0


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
