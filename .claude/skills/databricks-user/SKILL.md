---
name: databricks-user
description: Backlog の課題キー（例 DBX-12）を受け取り、カスタム属性（名前・メールアドレス・グループ）から Databricks ユーザーを追加する Terraform コードを作って PR を出す。「Databricksユーザーを作って」「DBX-12 を処理して」などと頼まれたとき、または /databricks-user で呼ばれたときに使う。
argument-hint: "[課題キー 例: DBX-12]"
---

# Databricks ユーザー追加（Backlog 課題 → Terraform → PR）

対象の課題キー: $ARGUMENTS
（空なら、ユーザーに課題キーを尋ねる。自動実行（環境変数 `CI=true`）のときは尋ねずに終了する）

## 大原則

- 判定・正規化・コード生成・Git 操作は **必ず `scripts/core` のスクリプトで行う**。自分で値を書き換えたり、.tf を手書きしたりしない。
- `scripts/core/` のファイル、`terraform/providers.tf`、`.github/` は変更しない。
- トークンや API キーを表示・出力・ファイル保存しない。
- `main` ブランチへ直接 commit / push しない。
- コマンドはリポジトリのルートで実行する。

## 手順

### 1. 課題を検証する

```bash
python3 -m scripts.core.run validate <課題キー>
```

結果は JSON で出る。終了コード 0 = OK、2 = チェック失敗、1 = 予期しないエラー。

### 2. 結果を判断する

- **`ok: false` のとき**：`errors` を読み、原因を日本語でわかりやすくまとめる。
  - 対話中（`CI` が未設定）：ユーザーに原因と直し方（例：Backlog でグループ名を「data-engineers」に修正）を伝えて終了。値を推測して先へ進めない。
  - 自動実行（`CI=true`）：次のコマンドで Backlog にコメントして終了する。
    ```bash
    python3 -m scripts.core.run comment <課題キー> --message "<原因と直し方>"
    ```
- **`ok: true` で `warnings` があるとき**：正規化の内容（例：大文字を小文字に統一、グループ名の大文字小文字違いを既存名に合わせた）を確認する。
  - 対話中：ユーザーに警告を見せて「この内容で進めてよいか」を確認してから先へ進む。
  - 自動実行：そのまま進め、警告は PR 本文に必ず書く。
- `errors` に `databricks_unreachable` がある場合は設定や接続の問題。再実行せず、その旨を報告して終了。

### 3. Terraform ファイルを作る

```bash
python3 -m scripts.core.run render <課題キー>
```

出力の `tf_file` に作られたファイルを `Read` で開き、`user_name` と `display_name`、グループが検証結果の `normalized` と一致しているか確認する。
`terraform` コマンドがあれば `terraform -chdir=terraform fmt -check` も実行する（無ければ省略してよい）。

### 4. PR 本文を書く

`/tmp/pr_body_<課題キー>.md` に、次の見出しで日本語の PR 本文を書く。

```markdown
## 概要
（誰を、どのグループに追加するか。1〜2文）

## 申請値と登録値
| 項目 | 申請の値 | 登録する値 |
（名前・メールアドレス・グループ。validate の input と normalized から）

## チェック結果
（validate の checks を表にする）

## レビューで見てほしい点
（warnings があれば具体的に。無ければ「特になし」）

> このPRは Claude（Skill: databricks-user）が作成しました。マージ前に terraform plan を確認してください。
```

### 5. PR を作る

```bash
python3 -m scripts.core.run pr <課題キー> --body-file /tmp/pr_body_<課題キー>.md
```

このコマンドがブランチ作成・commit・push・PR 作成・Backlog へのコメントまで行う。

### 6. 報告する

PR の URL と、登録した値（名前・メール・グループ）を短く報告して終了する。
