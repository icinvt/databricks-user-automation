#!/usr/bin/env bash
# セルフホストランナー用 EC2（Ubuntu 24.04）の初期セットアップ。
# 使い方（EC2 にセッションマネージャーで接続して）:
#   sudo bash setup-runner.sh
# この後、GitHub の画面に表示されるコマンドで actions-runner を登録します（手順書 ステップ3 参照）。
set -euo pipefail

echo "== 基本ツール =="
apt-get update -y
apt-get install -y git python3 jq curl unzip ca-certificates gnupg

echo "== GitHub CLI =="
install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg -o /etc/apt/keyrings/githubcli-archive-keyring.gpg
chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
  > /etc/apt/sources.list.d/github-cli.list
apt-get update -y && apt-get install -y gh

echo "== Terraform（生成コードの fmt チェック用。任意）=="
curl -fsSL https://apt.releases.hashicorp.com/gpg | gpg --dearmor -o /etc/apt/keyrings/hashicorp.gpg
echo "deb [signed-by=/etc/apt/keyrings/hashicorp.gpg] https://apt.releases.hashicorp.com $(. /etc/os-release && echo "$VERSION_CODENAME") main" \
  > /etc/apt/sources.list.d/hashicorp.list
apt-get update -y && apt-get install -y terraform

echo "== ランナー専用ユーザー =="
id runner >/dev/null 2>&1 || useradd -m -s /bin/bash runner

echo "== Claude Code（runner ユーザーに入れる。自動型Bで使用）=="
sudo -u runner bash -lc 'curl -fsSL https://claude.ai/install.sh | bash'
sudo -u runner bash -lc 'grep -q ".local/bin" ~/.bashrc || echo "export PATH=\$HOME/.local/bin:\$PATH" >> ~/.bashrc'

echo
echo "完了。次は runner ユーザーで actions-runner を登録してください:"
echo "  sudo -iu runner"
echo "  （GitHub の Settings → Actions → Runners → New self-hosted runner に出るコマンドを実行）"
