#!/usr/bin/env bash
# Claude Code status line — identity/model, then usage when available.

input=$(cat)

model=$(echo "$input" | jq -r '.model.display_name // "--"')
calm=""
calm_file="$HOME/.claude/calm-statusline"
if [ -f "$calm_file" ] && [ ! -L "$calm_file" ] && [ "$(head -c 8 "$calm_file")" = "on" ]; then
    calm=$(printf ' \033[90m·\033[0m \033[38;5;79mcalm\033[0m')
fi
cwd=$(echo "$input" | jq -r '.workspace.current_dir // .cwd // ""')
user_name=$(id -un)
host_name=$(hostname -s)
directory=${cwd:-"--"}
case "$directory" in
  "$HOME") directory="~" ;;
  "$HOME"/*) directory="~/${directory#"$HOME"/}" ;;
esac

repo_branch=""
if [ -n "$cwd" ] && [ -d "$cwd" ]; then
  if root=$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null); then
    repo=$(basename "$root")
    branch=$(git -C "$cwd" symbolic-ref --short HEAD 2>/dev/null \
      || git -C "$cwd" describe --tags --exact-match 2>/dev/null \
      || git -C "$cwd" rev-parse --short HEAD 2>/dev/null)
    repo_branch=" [${repo}@${branch}]"
  fi
fi

fmt_tokens() {
  awk -v n="$1" 'BEGIN {
    if (n >= 1000000)   printf "%.1fM", n / 1000000
    else if (n >= 1000) printf "%.1fk", n / 1000
    else                printf "%d", n
  }'
}

printf '\033[32m%s@%s\033[0m:\033[34m%s\033[0m%s \033[90m│\033[0m \033[36m%s\033[0m%s\n' \
  "$user_name" "$host_name" "$directory" "$repo_branch" "$model" "$calm"

# Combined input totals include cache tokens. Use the breakdown so In and
# Cache are separate; Cache includes both cache writes and cache reads.
usage=$(echo "$input" | jq -r '
  .context_window.current_usage
  | select(type == "object")
  | select((.input_tokens | type) == "number" and (.output_tokens | type) == "number")
  | [.input_tokens, .output_tokens,
     ((.cache_creation_input_tokens // 0) + (.cache_read_input_tokens // 0))]
  | @tsv')
if [ -n "$usage" ]; then
  IFS=$'\t' read -r in_tok out_tok cache_tok <<< "$usage"
  printf 'In: %s \033[90m│\033[0m Out: %s \033[90m│\033[0m Cache: %s' \
    "$(fmt_tokens "$in_tok")" "$(fmt_tokens "$out_tok")" "$(fmt_tokens "$cache_tok")"
  pct=$(echo "$input" | jq -r '.context_window.used_percentage | select(type == "number")')
  if [ -n "$pct" ]; then
    # Choose the color using the raw percentage, before rounding for display.
    pct_color=$(awk -v n="$pct" 'BEGIN {
      if (n >= 70) print "31"
      else if (n >= 50) print "38;5;208"
      else if (n >= 40) print "33"
      else print "32"
    }')
    printf ' \033[90m│\033[0m ctx: \033[%sm%.0f%%\033[0m' "$pct_color" "$pct"
  fi
  printf '\n'
fi
