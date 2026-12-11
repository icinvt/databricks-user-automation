# databricks-user-automation

Backlog の課題（カスタム属性: 名前・メールアドレス・グループ）から、Databricks ユーザーを追加する Terraform コードを作り、PR を出します。
詳しい構築手順は「構築手順書（初心者向け）」を参照してください。

## 3つの使い方

| 型 | 起動方法 | 処理するもの |
| --- | --- | --- |
| 対話型 | 手元で `claude` を起動し `/databricks-user DBX-12` | Claude Code + Skill |
| 自動型A | Backlog → Lambda → GitHub Actions（mode=a） | `scripts/core` のみ |
| 自動型B | Backlog → Lambda → GitHub Actions（mode=b） | Claude Code + Skill |

3つとも、判定・正規化・コード生成・Git 操作は `scripts/core` が行います。

## フォルダ構成

```
.claude/skills/databricks-user/SKILL.md   Claude への手順書（対話型・自動型B）
scripts/core/                             共通スクリプト（Python 標準ライブラリのみ）
  run.py            入口（fetch / validate / render / pr / all / comment）
  backlog_client.py 課題取得・カスタム属性抽出・コメント
  normalize.py      表記揺れの正規化
  databricks_client.py  ユーザー/グループの存在確認（読み取りのみ）
  validate.py       必須チェック
  render_tf.py      Terraform ファイル生成
  git_ops.py        ブランチ・commit・push・PR
terraform/                                providers.tf と生成された user_*.tf
lambda/backlog_webhook/handler.py         Backlog Webhook → repository_dispatch
.github/workflows/databricks-user.yml     自動型A/B
infra/runner-fargate/                     セルフホストランナー（Fargate・ジョブごとに起動）★標準
  Dockerfile / entrypoint.sh              ランナーのイメージ（1ジョブ実行して終了）
  build-and-push.sh                       イメージのビルドと ECR への push
  task-definition.json                    ECS タスク定義（<ACCOUNT_ID> を置き換えて登録）
  lambda-iam-policy.json                  Lambda に追加する権限（RunTask / PassRole）
infra/runner-ec2/setup-runner.sh          （別案）EC2 に常駐ランナーを置く場合の初期設定
tests/                                    テスト（pytest）
```

## すぐ試す（接続なし・モック）

```bash
cp .env.example .env
export MOCK_DATABRICKS_GROUPS=data-engineers,analysts MOCK_DATABRICKS_USERS=ichiro.suzuki@example.com
python3 -m scripts.core.run validate DBX-1 --issue-json tests/fixtures/issue_ok.json
python3 -m pytest -q
```

## 終了コード

- 0: 成功
- 1: 予期しないエラー（設定ミス・接続失敗など）
- 2: 申請内容のチェックで不合格（Backlog にコメントして終了）
