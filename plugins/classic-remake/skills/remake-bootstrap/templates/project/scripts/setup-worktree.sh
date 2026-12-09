#!/usr/bin/env bash
#
# 为 git worktree 补齐主检出里被 gitignore、但工具和测试离不开的文件：原物、取证产物、私有素材包。
#
# 新建的 worktree 只有 git 追踪的文件。缺了被忽略的证据目录，生成器、文档门禁、开发服务器和内容测试都会失败，
# 而且失败方式看起来像本次改动引入的回归。
#
# 用法：在 worktree 内运行 `bash scripts/setup-worktree.sh`。可重复运行；已有的真实文件不覆盖。
#
# 要链接的条目从主检出的实际忽略状态推导，不在这里逐个列出：新增一类证据产物时脚本不会漏掉。

set -euo pipefail

# 这些目录下，凡是主检出里被忽略的条目都链接过来。按项目调整。
LINK_ROOTS=(ref reverse)
# 另外要借用的单个路径，例如私有素材包的检出位置。
EXTRA_LINKS=()
# 永不链接：每个 worktree 各自重建的可写目录。共享可写证据会让别的会话重新生成时，这里的测试跟着失败。
NEVER_LINK=(reverse/work tmp node_modules)

worktree_root=$(git rev-parse --show-toplevel)
common_dir=$(git rev-parse --path-format=absolute --git-common-dir)
main_root=$(dirname "$common_dir")

if [ "$worktree_root" = "$main_root" ]; then
  echo "这里就是主检出（$main_root），无需补链接。" >&2
  exit 1
fi

# worktree 私有的 info/exclude 不会被读取，`dir/` 形式的忽略规则也匹配不到符号链接，
# 所以链接要逐条登记进共享的 info/exclude，否则 worktree 的 `git status` 永远不干净。
exclude_file="$common_dir/info/exclude"
mkdir -p "$(dirname "$exclude_file")"
touch "$exclude_file"

linked=0
kept=0

never_linked() {
  local relative=$1 blocked
  for blocked in ${NEVER_LINK[@]+"${NEVER_LINK[@]}"}; do
    case "$relative" in
      "$blocked" | "$blocked"/*) return 0 ;;
    esac
  done
  return 1
}

register_exclude() {
  grep -qxF "$1" "$exclude_file" || printf '%s\n' "$1" >> "$exclude_file"
}

link_from_main() {
  local relative=${1%/}
  local source="$main_root/$relative"
  local target="$worktree_root/$relative"

  never_linked "$relative" && return 0
  [ -e "$source" ] || return 0
  if [ -L "$target" ]; then
    kept=$((kept + 1))
    register_exclude "$relative"
    return 0
  fi
  if [ -e "$target" ]; then
    echo "  跳过 $relative（worktree 里已有真实文件，不覆盖）"
    return 0
  fi
  mkdir -p "$(dirname "$target")"
  ln -s "$source" "$target"
  register_exclude "$relative"
  echo "  链接 $relative"
  linked=$((linked + 1))
}

for root in ${LINK_ROOTS[@]+"${LINK_ROOTS[@]}"}; do
  [ -d "$main_root/$root" ] || continue
  while IFS= read -r entry; do
    case "$(basename "$entry")" in
      .DS_Store | Thumbs.db) continue ;; # 宿主垃圾不跟进 worktree
    esac
    link_from_main "$entry"
  done < <(git -C "$main_root" ls-files --others --ignored --exclude-standard --directory -- "$root/")
done

for extra in ${EXTRA_LINKS[@]+"${EXTRA_LINKS[@]}"}; do
  link_from_main "$extra"
done

echo
echo "已链接 $linked 项，$kept 项此前已链接。"
echo
echo "还要在 worktree 内单独安装依赖（不要链接主检出的依赖目录）。"
echo "跑浏览器端到端测试时给这次运行一个独立端口，否则测试框架会复用主检出的开发服务器，测到的是主检出的工作区。"
