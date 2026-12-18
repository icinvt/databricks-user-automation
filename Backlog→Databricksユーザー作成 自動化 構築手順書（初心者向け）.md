# Backlog→Databricksユーザー作成 自動化 構築手順書（初心者向け）

Dec 11, 2026 · @HIROYUKI KAWAGUCHI

## 全体像

3つの型は入口が違うだけで、検証・.tf作成・PR作成はすべて同じ `scripts/core` が行います。そのため、どの型で処理しても同じ申請からは同じ .tf ができます。

*Diagram: 3つの入口は、どれも同じ scripts/core に行き着く (構成図 · 3つの入口と共通スクリプト)*

進め方は次の4ステップです。各ステップの最後にテストを行い、動くことを確かめてから次へ進みます。

1. scripts/core をローカルで動かす（モック → 実環境）
2. 対話型：手元のClaude CodeでSkillを使う（Proプラン、追加費用なし）
3. 自動型A：Lambda・セルフホストランナー・workflowを追加する（Claudeなし）
4. 自動型B：同じworkflowを mode=b で動かす（Claude Skill、検証中はProのOAuthトークン）

コード一式は `databricks-user-automation.zip` にまとめてあります（チャットに添付）。

### Backlogの状態との連動

課題の状態は、Actionsが自動で「処理中」「処理済み」に変えます。申請者が最後に「完了」にします。

| Backlogの状態 | Gitの処理 | 運用の状態 |
| --- | --- | --- |
| 未対応 | なし | 申請直後 |
| 処理中 | コード作成・PRオープン。課題が更新されたら同じPRを更新 | 承認待ち |
| 処理済み | マージ・apply・ブランチ削除 | 申請者の確認待ち |
| 完了 | なし | 申請者が確認して手動で完了にする |

- 「処理済み」「完了」の課題は、更新されても何もしません。
- PRがマージされずに閉じられた場合は、ブランチを削除して「未対応」に戻します（差し戻し）。
- ステータス変更やコメントだけの更新では動きません。名前・メールアドレス・グループが変わったときだけ動きます。
- 課題の更新でメールアドレスが変わった場合は、古い .tf を消して新しいメールアドレスで作り直します。

## 環境準備（最初に1回だけ）

以下をすべて揃えてから構築に入ります。取得した値は、パスワード管理ツールなど安全な場所にメモしてください。**チャットやGitHubのコードには絶対に貼らない**でください。

### Backlog

- [x] **連携専用ユーザーのAPIキー**を発行する（個人設定 → API → 登録）。テスト中は自分のキーでも構いません
- [x] スペースのドメインを控える（例：`yourspace.backlog.jp`。ブラウザのアドレスバーに表示されているもの）
- [x] 対象プロジェクトのキーを控える（例：`DBX`）ACCT
- [x] カスタム属性の**表示名**を確認する（既定では `名前` / `メールアドレス` / `グループ`。違う名前の場合は後で環境変数で指定します）
- [x] （推奨）課題種別「Databricksユーザー申請」を作る。Lambdaがこの種別の課題だけを処理するようになります

### GitHub

- [x] **Private** リポジトリを作る（例：`databricks-user-automation`）。セルフホストランナーを使うため、Publicにはしないでください
- [x] Settings → Actions → General → Workflow permissions で **Read and write permissions** を選び、**Allow GitHub Actions to create and approve pull requests** にチェックを入れる（これがないとPRを作れません）
- [x] Lambda用の **Fine-grained personal access token** を発行する（Settings → Developer settings）
  - Repository access：このリポジトリだけ
  - Permissions：Contents = Read and write、Administration = Read and write（Fargateランナーの登録用）、Metadata = Read（`repository_dispatch` の送信に必要）
  - 有効期限：90日程度（期限切れになったら再発行）
- [x] ローカルPCに `gh`（GitHub CLI）を入れて、`gh auth login` を済ませる

### Databricks

- [x] **ワークスペース**を用意し、自分がワークスペース管理者であることを確認する（アカウントを作っただけでは、ワークスペースがない場合があります）
- [x] ワークスペースのURLを控える（例：`https://dbc-xxxx.cloud.databricks.com`）
- [x] **個人アクセストークン（PAT）**を発行する（右上のユーザー名 → Settings → Developer → Access tokens）。本番ではサービスプリンシパルに切り替えます
- [x] テスト用のグループを2つ作る（例：`data-engineers`、`analysts`）。Settings → Identity and access → Groups

### AWS

- [x] ルートユーザーにMFAを設定し、普段の作業は**管理者権限のIAMユーザー（またはIAM Identity Center）**で行う
- [x] リージョンを **東京（ap-northeast-1）** に統一する
- [x] **Budgets** で月の予算アラートを作る（例：月10ドルを超えたらメール）

### Claude

- [x] ローカルPCにClaude Codeを入れて、`claude` → `/login` でProプランのアカウントでログインする
- [ ] 自動型Bに進むときに `claude setup-token` でトークンを発行する（ステップ4で説明します）

### ローカルPCに必要なツール

| ツール | 確認コマンド | 用途 |
| --- | --- | --- |
| Git | `git --version` | ブランチ作成・push |
| Python 3.10以上 | `python3 --version` | 共通スクリプト（追加ライブラリ不要） |
| GitHub CLI | `gh --version` | PR作成 |
| Claude Code | `claude --version` | 対話型・自動型B |
| Terraform（任意） | `terraform version` | 生成したコードの書式チェック |
| AWS CLI | `aws --version` | イメージのpush・動作確認 |
| Docker（Docker Desktop など） | `docker --version` | Fargateランナーのイメージ作成 |

Windowsの場合は **WSL2（Ubuntu）** 上で作業すると、この手順書のコマンドをそのまま使えます。

## ステップ1：共通スクリプト（scripts/core）をローカルで動かす

ゴールは、手元のPCで「課題キーを渡すと、チェック済みの .tf ファイルができる」状態にすることです。3つの型はすべてこのスクリプトを使います。

### 1-1. リポジトリに配置する

1. 配布した `databricks-user-automation.zip` を展開する
2. GitHubで作った空のPrivateリポジトリにpushする

```bash
cd databricks-user-automation
git init -b main
git add -A
git commit -m "initial commit"
git remote add origin https://github.com/<あなたのID>/databricks-user-automation.git
git push -u origin main
```

### 1-2. まずは接続なし（モック）で動かす

BacklogにもDatabricksにも接続せず、同梱のテスト用課題（`tests/fixtures/*.json`）で動作を確認します。

```bash
export MOCK_DATABRICKS_GROUPS=data-engineers,analysts
export MOCK_DATABRICKS_USERS=ichiro.suzuki@example.com

# 正常な課題（全角＠や大文字が混ざっている）
python3 -m scripts.core.run validate DBX-1 --issue-json tests/fixtures/issue_ok.json

# 存在しないグループ → 終了コード 2、候補が表示される
python3 -m scripts.core.run validate DBX-2 --issue-json tests/fixtures/issue_bad_group.json; echo "exit=$?"

# 自動テスト（pytest が無ければ pip install pytest）
python3 -m pytest -q
```

**確認ポイント**

- DBX-1 の結果が `"ok": true` で、`normalized.email` が `taro.yamada@example.com`、`groups` が `data-engineers` になっている
- DBX-2 の結果が `"ok": false` で、メッセージに「候補: data-engineers」と出ている
- pytest の結果が `23 passed`

### 1-3. .env を作る

```bash
cp .env.example .env
```

`.env` を開き、環境準備で控えた値を入れます。モック用の2行はコメントアウトのままにします。`.env` は `.gitignore` に入っているので、Gitにはコミットされません。

| 項目 | 入れる値 |
| --- | --- |
| `BACKLOG_HOST` | `yourspace.backlog.jp`（`https://` は付けない） |
| `BACKLOG_API_KEY` | BacklogのAPIキー |
| `DATABRICKS_HOST` | `https://dbc-xxxx.cloud.databricks.com` |
| `DATABRICKS_TOKEN` | DatabricksのPAT |
| `ALLOWED_EMAIL_DOMAINS` | 任意。社内ドメインだけ許可したいとき（例：`example.co.jp`） |

### 1-4. 実際の環境で動かす

1. Backlogでテスト用の課題を1件作る（名前・メールアドレス・グループを入力。グループは環境準備で作った `data-engineers`）
2. 課題キー（例：`DBX-1`）で次を順に実行する

```bash
# 1) カスタム属性と状態（status）が取れるか
python3 -m scripts.core.run fetch DBX-1

# 2) チェック（Databricksに実際に問い合わせる）。新しい課題なら action が create になる
python3 -m scripts.core.run validate DBX-1

# 3) 作られる .tf の中身を表示するだけ（ファイルもブランチも作らない）
python3 -m scripts.core.run render DBX-1 --dry-run

# 4) 実行される Git コマンドを表示するだけ（何も実行しない）
python3 -m scripts.core.run pr DBX-1 --dry-run
```

**確認ポイント**

- `fetch` の `available_fields` に `名前` / `メールアドレス` / `グループ` が並んでいる。並んでいない場合は、`.env` の `BACKLOG_FIELD_*` を実際の表示名に合わせる
- `validate` の `checks` で `duplicate_databricks` と `groups_exist` が `pass` になっている（`pass(mock)` ではない）

`--dry-run` ではファイルもブランチも作られないので、後片付けは不要です。

### 1-5. 本当にPRを作ってみる

```bash
python3 -m scripts.core.run all DBX-1
```

GitHubにPRができ、Backlogの課題に「PRを作成しました」とコメントが付き、**状態が「処理中」**になれば成功です。

続けて、Backlogで課題のグループを変えてから同じコマンドをもう一度実行します。**同じPRに新しいcommitが追加され**、Backlogに「課題の更新内容をPRに反映しました」とコメントが付くことを確認してください。

確認が終わったら、**PRを閉じ、ブランチを削除し、Backlogの状態を手で「未対応」に戻して**ください。マージ後・クローズ後の自動処理はステップ3で作るので、この時点ではまだ自動で戻りません。

## ステップ2：対話型（手元のClaude Code＋Skill）

ゴールは、ターミナルで `/databricks-user DBX-1` と打つと、Claudeが確認を取りながらPRまで作る状態にすることです。ProプランのClaude Codeで動くので、追加料金はかかりません。

### 2-1. Skillの置き場所を確認する

Skillは、zipの中の `.claude/skills/databricks-user/SKILL.md` にすでに入っています。リポジトリの中にあるので、**このリポジトリでClaudeを起動したときだけ**使えます。自動型Bもこれと同じファイルを使います。

SKILL.md に書いてある主な内容は次のとおりです。

- 判定・正規化・コード生成・Git操作は必ず `scripts/core` で行う（Claudeに .tf を手書きさせない）
- チェック不合格なら、原因と直し方を説明して終了する
- 警告（表記揺れの補正など）があれば、ユーザーに確認してから進む
- PR本文はClaudeが日本語で書く

### 2-2. 起動して実行する

```bash
cd databricks-user-automation      # 必ずリポジトリ直下で
claude                              # Proプランでログイン済みであること
```

Claudeの画面で次のように入力します。

```text
/databricks-user DBX-1
```

「DBX-1 のDatabricksユーザーを作って」のように普通の文章で頼んでも、Skillが選ばれます。

### 2-3. 実行中に聞かれること

Claudeはコマンドを実行する前に許可を求めます。内容を読んで、問題なければ許可してください。

| 聞かれる操作 | 判断の目安 |
| --- | --- |
| `python3 -m scripts.core.run validate/render/pr ...` | 許可してよい |
| `/tmp/pr_body_DBX-1.md` への書き込み | 許可してよい（PR本文の下書き） |
| 上記以外のファイル編集や、`git push --force` など | 拒否して、理由を聞く |

毎回同じ許可を求められるのが面倒になったら、Claudeの画面で `/permissions` を開き、`Bash(python3 -m scripts.core.run *)` を許可リストに追加できます。

### 2-4. テスト

1. **正常系**：ステップ1で使った課題（PRを閉じ、ブランチを削除したもの）でもう一度実行し、PRができることを確認する
2. **表記揺れ**：メールアドレスを `Taro.Yamada＠Example.com`（全角＠・大文字）にした課題を作り、Claudeが「小文字に統一します。よいですか？」と確認してくることを確認する
3. **不合格**：グループを `data-engineer`（sが無い）にした課題を作り、Claudeが「候補：data-engineers」と直し方を示し、**PRを作らずに終了する**ことを確認する

どのテストでも、作られたPRの本文、Backlogのコメント、`terraform/` 以外のファイルが変更されていないこと（`git status`）を確認してください。

## ステップ3：自動型A（Backlog → Lambda → GitHub Actions、Claudeなし）

ゴールは、Backlogで課題を作るだけで、人の操作なしにPRができる状態にすることです。いきなり全部をつながず、**Actions単体 → Fargateランナーの準備 → Lambda → Backlog** の順に、1つずつつないで確認します。

### 3-1. GitHubにシークレットと変数を登録する

リポジトリの Settings → Secrets and variables → Actions を開きます。秘密の値は **Secrets** タブ、秘密でない値は **Variables** タブに登録します。

| 種類 | 名前 | 値の例 |
| --- | --- | --- |
| Secret | `BACKLOG_API_KEY` | BacklogのAPIキー |
| Secret | `DATABRICKS_TOKEN` | DatabricksのPAT |
| Variable | `BACKLOG_HOST` | `yourspace.backlog.jp` |
| Variable | `DATABRICKS_HOST` | `https://dbc-xxxx.cloud.databricks.com` |
| Variable（任意） | `BACKLOG_FIELD_NAME` / `_EMAIL` / `_GROUP` | カスタム属性の表示名が既定と違う場合だけ |
| Variable（任意） | `ALLOWED_EMAIL_DOMAINS` | `example.co.jp` |
| Variable | `TF_STATE_BUCKET` | 3-3で作るS3バケット名（例：`dbx-tfstate-123456789012`） |
| Variable（任意） | `BACKLOG_STATUS_OPEN` / `_IN_PROGRESS` / `_RESOLVED` / `_CLOSED` | Backlogのステータス名が既定（未対応・処理中・処理済み・完了）と違う場合だけ |

`RUNNER_LABELS` はまだ登録しません（未登録の間はGitHubホストランナーで動きます）。

### 3-2. まずGitHubホストランナーで手動実行する

1. Actions タブ → 左の一覧から **databricks-user** → **Run workflow**
2. `issue_key` に課題キー（例：`DBX-1`。PRとブランチは削除済みのもの）、`mode` に `a` を入れて実行
3. 実行ログの「\[A\] 検証 → Terraform 作成 → PR」が緑になり、PRができることを確認

ここで失敗する場合は、ほとんどがシークレット・変数の登録ミスか、「環境準備」のWorkflow permissionsの設定漏れです。

### 3-3. セルフホストランナー（Fargate・ジョブごとに起動）を用意する

ランナーは常駐させません。**課題が来たときだけLambdaがFargateタスクを起動**し、ランナーはジョブを1件実行したら自動で終了・登録解除されます。毎回まっさらな環境で動くので、トークンや作業ファイルが残りません。デフォルトVPCのパブリックサブネットに置き、受信はすべて拒否するので、NAT Gatewayは不要です。

**1) ランナーのイメージをECRに置く**（手元のPCで実行。DockerとAWS CLIが必要）

```bash
aws configure                                # 初回のみ。リージョンは ap-northeast-1
bash infra/runner-fargate/build-and-push.sh   # 最新のランナーを入れてビルドし、ECRにpush
```

最後に `push 完了: <アカウントID>.dkr.ecr.ap-northeast-1.amazonaws.com/dbx-gh-runner:latest` と出れば成功です。GitHubは古いバージョンのランナーを受け付けなくなるため、**月に1回はこのスクリプトを再実行**してください。

**2) ロール・ロググループ・state用のS3バケットを作る**

1. **タスク実行ロール**：IAM → ロール → ロールを作成 → 信頼されたエンティティ「AWSのサービス」→ ユースケース「Elastic Container Service Task」→ ポリシー `AmazonECSTaskExecutionRolePolicy` → 名前 `ecsTaskExecutionRole`（すでにあれば不要）
2. **ロググループ**：CloudWatch → ロググループ → 作成 → 名前 `/ecs/dbx-gh-runner`、保持期間は1か月
3. **Terraformのstate用S3バケット**：S3 → バケットを作成 → 名前 `dbx-tfstate-<アカウントID>`（世界で一意な名前が必要）、リージョン ap-northeast-1、「パブリックアクセスをすべてブロック」は既定のまま、**バケットのバージョニングを有効にする**（stateを誤って壊しても戻せるように）
4. **ランナーのタスクロール**：IAM → ロール → ロールを作成 → 「AWSのサービス」→「Elastic Container Service Task」→ ポリシーは付けずに名前 `dbx-runner-task-role` で作成 → 作ったロールを開き「許可を追加」→「インラインポリシーを作成」→ JSONタブに `infra/runner-fargate/task-role-policy.json` の中身を貼り付け（`<TF_STATE_BUCKET>` を3のバケット名に置き換え）→ 名前 `tfstate-access` で作成

タスクロールは、マージ後の `terraform apply` がS3のstateを読み書きするために使います。AWSのアクセスキーをGitHubに置かずに済みます。

**3) ECSクラスタとタスク定義を作る**

1. ECS → クラスター → クラスターの作成 → 名前 `dbx-runners`、インフラストラクチャは **AWS Fargate** のみ
2. `infra/runner-fargate/task-definition.json` の `<ACCOUNT_ID>`（3か所）を、自分のアカウントID（12桁の数字）に置き換える
3. ECS → タスク定義 → **JSONを使用した新しいタスク定義の作成** → 2の中身を貼り付けて作成（1 vCPU・2 GB）

**4) ネットワークの値を控える**

1. VPC → セキュリティグループ → 作成：名前 `dbx-runner-sg`、VPCはデフォルトVPC、**インバウンドルールは追加しない**（アウトバウンドは全許可のまま）
2. VPC → サブネット で、デフォルトVPCのサブネットIDを2つ控える（例：`subnet-aaaa`、`subnet-cccc`）

ここで決めた値（クラスタ名 `dbx-runners`、タスク定義名 `dbx-gh-runner`、サブネットID、セキュリティグループID）は、3-4でLambdaに設定します。ランナーを起動するのはLambdaなので、動作確認は3-5でまとめて行います。

**費用の目安**：タスクが動くのは1件あたり数分だけなので、学習用途ならECRの保管料を含めても月数十円〜数百円程度です。ジョブが来ないまま待ち続けないよう、ランナーは最大40分で自動停止します（タスク定義の `RUNNER_MAX_MINUTES`）。EC2に常駐させる別案は `infra/runner-ec2/setup-runner.sh` に残してあります。

### 3-4. Lambdaを作る

LambdaはWebhookを受け取ると、**Fargateランナーの起動**と**workflowの起動**を順に行います。ランナーの起動に失敗した場合は、workflowを起動しません（ランナーのいないジョブが待ち続けるのを防ぐため）。

1. Lambda → 関数の作成 → 一から作成
   - 関数名：`backlog-webhook`
   - ランタイム：**Python 3.12**
2. コードタブで `lambda_function.py` の中身をすべて消し、zip内の `lambda/backlog_webhook/handler.py` の中身を貼り付けて **Deploy**（ハンドラー名は既定の `lambda_function.lambda_handler` のままでOK）
3. 設定 → 一般設定 → タイムアウトを **30秒** に変更
4. 設定 → 環境変数 に次を登録

| キー | 値 |
| --- | --- |
| `WEBHOOK_TOKEN` | 合言葉。手元で `python3 -c "import secrets;print(secrets.token_urlsafe(32))"` を実行して作る |
| `GITHUB_REPO` | `<ID>/databricks-user-automation` |
| `GITHUB_TOKEN` | 環境準備で作ったFine-grained PAT（Contents と Administration が Read and write） |
| `TARGET_ISSUE_TYPE` | `Databricksユーザー申請`（課題種別で絞らない場合は登録しない） |
| `DEFAULT_MODE` | `a` |
| `RUNNER_LAUNCH` | `fargate` |
| `RUNNER_LABEL` | `dbx-fargate` |
| `ECS_CLUSTER` | `dbx-runners` |
| `ECS_TASK_DEFINITION` | `dbx-gh-runner` |
| `ECS_SUBNETS` | 3-3で控えたサブネットID（カンマ区切り。例：`subnet-aaaa,subnet-cccc`） |
| `ECS_SECURITY_GROUPS` | 3-3で作ったセキュリティグループのID（例：`sg-0123abcd`） |
| `GITHUB_WEBHOOK_SECRET` | GitHub Webhookの合言葉（3-6で使う）。`WEBHOOK_TOKEN` と同じ方法で別の値を作る |
| `WATCH_FIELDS`（任意） | 「課題の更新」で起動するカスタム属性名。既定は `名前,メールアドレス,グループ` |
| `SKIP_STATUSES`（任意） | この状態の課題は無視する（ランナーも起動しない）。既定は `処理済み,完了` |

5. **権限を追加する**：設定 → アクセス権限 → 実行ロール名をクリック → IAMの画面で「許可を追加」→「インラインポリシーを作成」→ JSONタブに `infra/runner-fargate/lambda-iam-policy.json` の中身を貼り付け（`<ACCOUNT_ID>` を自分のアカウントIDに置き換え）→ 名前 `run-runner-task` で作成
6. 設定 → 関数URL → 作成 → 認証タイプ **NONE** → 保存。表示されたURL（`https://xxxx.lambda-url.ap-northeast-1.on.aws/`）を控える

`RUNNER_LAUNCH` を登録しなければ、Lambdaはランナーを起動せず、workflowの起動だけを行います（GitHubホストランナーのまま試したい場合）。

`GITHUB_TOKEN` を環境変数に置くのは学習用の簡易版です。本番ではSecrets Managerに保存し、代わりに `GITHUB_TOKEN_SECRET_ARN` を設定してください（Lambdaのロールに `secretsmanager:GetSecretValue` の許可が必要です）。

### 3-5. Lambdaを単体でテストする

まず、リポジトリ変数 `RUNNER_LABELS` に `["dbx-fargate"]` を登録します（角かっこと二重引用符もそのまま入れる）。これでworkflowは、Lambdaが起動したFargateランナーで動くようになります。

次に、Lambdaのテストタブで次のイベントを保存して実行します（BacklogからのWebhookを真似たもの）。`token` と `key_id` は自分の値に変えてください。

```json
{
  "queryStringParameters": {"token": "<WEBHOOK_TOKEN の値>"},
  "isBase64Encoded": false,
  "body": "{\"type\":1,\"project\":{\"projectKey\":\"DBX\"},\"content\":{\"key_id\":1,\"issueType\":{\"name\":\"Databricksユーザー申請\"}}}"
}
```

1. 結果が `dispatched DBX-1 mode=a runner_task=arn:aws:ecs:…` なら成功
2. ECS → クラスター `dbx-runners` → タスク で、タスクが PROVISIONING → RUNNING になることを確認（起動に1〜2分）
3. GitHubの Settings → Actions → Runners に `dbx-dbx-1-…` というランナーが現れ、Actionsタブでジョブがそのランナーで動くことを確認（ログ先頭の `runner=` も同じ名前）
4. ジョブが終わると、ECSのタスクが STOPPED になり、Runnersの一覧からも消えることを確認
5. `token` を書き換えて実行し、`403 forbidden` になることも確認

**これ以降の手動実行について**：Fargateランナーにした後は、Actions画面の Run workflow ではランナーが起動しないため、ジョブが待ち続けます。課題キーを指定して手動で動かしたいときは、Lambdaのテストタブで次のイベントを実行してください（関数URLを通らない直接実行だけを受け付けるので、合言葉は不要です）。

```json
{"issue_key": "DBX-1", "mode": "a"}
```

### 3-6. BacklogのWebhookをつなぐ

**Backlog**（課題の追加・更新でPRを作る・更新する）

1. Backlogのプロジェクト設定 → インテグレーション → **Webhook** → Webhookを追加
2. WebHook URL：`<関数URL>?token=<WEBHOOK_TOKEN の値>`
3. 通知するイベント：**課題の追加** と **課題の更新** にチェック
4. 保存

**GitHub**（PRが閉じられたときに、マージ後処理用のランナーを起動する）

1. リポジトリの Settings → Webhooks → **Add webhook**
2. Payload URL：`<関数URL>`（`?token=` は付けない）
3. Content type：**application/json**
4. Secret：Lambdaの `GITHUB_WEBHOOK_SECRET` と同じ値
5. Which events：**Let me select individual events** を選び、**Pull requests** だけにチェック（Pushes のチェックは外す）
6. **Add webhook** を押し、一覧で緑のチェック（接続確認の ping が成功）になっていることを確認

PRが閉じられると、GitHubがworkflow `databricks-user-apply` を起動し、Lambdaがそのためのランナーを起動します。

### 3-7. 通しテスト

課題の状態が「未対応 → 処理中 → 処理済み → 完了」と進むことを、順に確かめます。

| 順 | 操作 | 期待する結果 |
| --- | --- | --- |
| 1 | Backlogで課題種別「Databricksユーザー申請」の課題を作る | PRができ、Backlogにコメントが付き、状態が「処理中」になる |
| 2 | 同じ課題のグループを変えて保存 | 同じPRにcommitが追加され、「更新内容をPRに反映しました」とコメントが付く |
| 3 | 同じ課題にコメントだけ書く、または担当者だけ変える | 何も起きない（Lambdaのログに `ignored`） |
| 4 | PRをマージする | `databricks-user-apply` が動き、Databricksにユーザーが追加され、ブランチが削除され、状態が「処理済み」になる |
| 5 | 「処理済み」の課題のグループを変える | 何も起きない（Lambdaのログに `ignored: status=処理済み`） |
| 6 | 別の課題を作り、できたPRをマージせずに Close する | ブランチが削除され、状態が「未対応」に戻り、「差し戻しました」とコメントが付く |
| 7 | 6の課題を直して保存 | 新しいPRができ、状態が「処理中」になる |
| 8 | 4の課題の状態を手で「完了」にする | 何も起きない（申請者の確認完了） |

動かないときは、上流から順に確認します：BacklogまたはGitHubのWebhook設定 → Lambda（CloudWatch Logs）→ ECS（タスクの一覧と停止理由）→ GitHub（Actionsタブ）。GitHubのWebhookは、Settings → Webhooks → 対象のWebhook → Recent Deliveries で、送信結果とLambdaの応答を見られます。

## ステップ4：自動型B（同じworkflowでClaude Skillを使う）

ゴールは、mode を `b` にするだけで、同じ流れの中でClaudeがSkillを使ってPRを作る状態にすることです。workflowにはBの手順がすでに入っているので、作業は認証の登録と切り替えだけです。

### 4-1. OAuthトークンを発行して登録する（検証用）

1. 手元のPCで次を実行すると、ブラウザが開きます。Proのアカウントで承認してください

```bash
claude setup-token
```

2. 表示されたトークン（`sk-ant-oat01-…`）を、GitHubの Secrets に `CLAUDE_CODE_OAUTH_TOKEN` として登録する。**トークンは一度しか表示されません**
3. Variables に `CLAUDE_AUTH_MODE` = `oauth` を登録する（未登録でも既定は `oauth`）

このトークンは有効期限が1年で、あなたのPro枠を消費します。手元で対話型を使っている時間帯にジョブを動かすと、使用量の上限に早く達することがあります。

### 4-2. 手動実行で試す

1. Lambdaのテストタブで `{"issue_key": "DBX-1", "mode": "b"}` を実行する（Fargateランナーが起動し、mode bでworkflowが動く）
2. Actionsのログの「\[B\] Skill を実行」で次を確認する
   - `claude --version` が表示されている（ランナーのイメージにClaude Codeが入っている）
   - `is_error: False` になっている
   - 「Claude の最終報告」にPRのURLと登録した値が書かれている
3. 「\[B\] 結果の確認」で `PR: https://…` が表示されている
4. 実行結果ページ下部の Artifacts から `claude-result-…` をダウンロードすると、Claudeの実行結果（JSON）を確認できる

ログの `cost_usd` は、APIで実行した場合に換算した参考値です。OAuth（サブスクリプション）では実際には請求されません。

### 4-3. Backlogから通しで試す

1. Lambdaの環境変数 `DEFAULT_MODE` を `b` に変える
2. Backlogで新しい申請課題を作る
3. PRとBacklogのコメントができることを確認する
4. 終わったら `DEFAULT_MODE` を `a` に戻す（普段は決まった処理のAで動かし、比較したいときだけBにする）

### 4-4. AとBを比べる観点

同じ内容の課題をAとBで1件ずつ処理し、次の点を比べてください。

| 観点 | 見るところ |
| --- | --- |
| 処理時間 | Actionsの実行時間（Aは数十秒、Bは1〜3分程度が目安） |
| 作られる .tf | 両方とも `render` が作るので、**中身が同じ**になるはず |
| PR本文 | Aは定型文、BはClaudeが警告の意味まで説明する |
| 不合格時のBacklogコメント | Aはエラーの列挙、Bは原因と直し方を文章で説明する |
| 使用量 | Bだけ、claude.ai の設定 → 使用量 でPro枠の消費が増える |

.tf の中身がAとBで違う場合は、ClaudeがSKILL.mdの手順を守っていません。SKILL.mdの「大原則」を見直してください。

## テストケース一覧

各ステップの最後に、次の課題をBacklogに作って確認します。結果が「PRなし」のケースでは、Backlogの課題にコメントが付くことも確認してください。テストのたびに、できたPRは閉じ、ブランチは削除します。

| No | 入力（名前 / メールアドレス / グループ） | 期待する結果 | 確認するチェック |
| --- | --- | --- | --- |
| 1 | 山田 太郎 / taro.yamada@example.com / data-engineers | PRあり。状態が「処理中」 | すべて pass、action = create |
| 2 | 山田　太郎（全角スペース） / Taro.Yamada＠Example.com / data-engineers | PRあり。メールは小文字・半角、名前の空白は半角1つ | 警告に「正規化しました」 |
| 3 | 山田 太郎 / taro.yamada@example.com / Data-Engineers | PRあり。グループは既存の data-engineers | 警告に「既存の data-engineers として扱いました」 |
| 4 | 山田 太郎 / taro.yamada@example / data-engineers | PRなし | email\_invalid |
| 5 | 山田 太郎 / taro.yamada@example.com / data-engineer | PRなし。コメントに「候補: data-engineers」 | group\_not\_found |
| 6 | 既にDatabricksにいる人のメールアドレス | PRなし | duplicate\_in\_databricks |
| 7 | No.1 をマージした後に、**別の課題**で同じメールアドレスを申請 | PRなし | duplicate\_in\_repo |
| 8 | No.1 のPRが開いたまま、同じ課題のメールアドレスを変更 | 同じPRが更新され、古い .tf は削除されて新しい .tf になる | action = update、removed\_files に古いファイル |
| 9 | グループ欄が空 | PRなし（更新の場合は既存のPRを変えない） | group\_missing |
| 10 | 課題種別が「タスク」など | Lambdaが無視する（Actionsが起動しない） | Lambdaのログに ignored |
| 11 | ALLOWED\_EMAIL\_DOMAINS を設定し、別ドメインで申請 | PRなし | email\_domain\_not\_allowed |
| 12 | 「処理済み」または「完了」の課題を更新 | 何も起きない（コメントも付かない） | Lambdaのログに ignored: status=… |
| 13 | PRをマージせずに閉じたのにブランチだけ残った状態で、課題を更新 | PRなし。コメントでブランチ削除を案内 | branch\_without\_pr |

No.2 と No.3 は、表記揺れの吸収を見るテストです。A・Bどちらでも同じ .tf になること、Bでは警告の内容がPR本文で説明されることを確認します。

## トラブルシューティング

| 症状 | よくある原因 | 対処 |
| --- | --- | --- |
| `BACKLOG_HOST が設定されていません` | .env またはリポジトリ変数の未登録 | 名前のスペルと、SecretsとVariablesのどちらに登録したかを確認 |
| `HTTP 401`（Backlog） | APIキーの誤り | キーを発行し直して登録し直す |
| `名前が空です` などが全部出る | カスタム属性の表示名が違う | `fetch` の `available_fields` を見て、`BACKLOG_FIELD_*` を合わせる |
| `HTTP 403`（Databricks） | PATの権限不足、ワークスペース管理者でない | 管理者ユーザーでPATを発行し直す |
| `gh pr create` で失敗 | Workflow permissionsでPR作成が許可されていない | 「環境準備＞GitHub」の設定を確認 |
| Actionsが「Waiting for a runner」のまま | Fargateタスクが起動していない、またはラベル不一致 | Lambdaのログ（RunTaskの結果）を確認し、`RUNNER_LABELS` と `RUNNER_LABEL` が一致しているか確認 |
| Lambdaが `403 forbidden` | Webhook URLの `?token=` が間違い | Lambdaの `WEBHOOK_TOKEN` と同じ値か確認 |
| Lambdaが `github error 404` | `GITHUB_REPO` の誤り、PATの対象リポジトリ外 | PATのRepository accessと権限（Contents: Read and write）を確認 |
| Bだけ `is_error: True` | トークン期限切れ、Proの使用量上限 | 時間を置いて再実行。続く場合は `claude setup-token` で再発行 |
| Bで「申請内容は正しいのに PR がありません」 | Claudeが許可されていないコマンドを使おうとした | Artifactsの claude-result.json で拒否された操作を見て、SKILL.md か `--allowedTools` を直す |
| branch\_without\_pr で止まる | PRを閉じたがブランチが残っている | 不要なら `backlog/<課題キー>` ブランチを削除 |
| Fargateタスクがすぐ STOPPED になる | イメージを取得できない、ロググループが無い、実行ロールの誤り | ECSのタスク詳細の「停止理由」を読む。イメージのpush（3-3の1）とロググループ（3-3の2）を確認 |
| Run workflow で実行したジョブが待ち続ける | Fargate版では Run workflow でランナーが起動しない | そのジョブはキャンセルし、Lambdaのテストから `{"issue_key": …, "mode": …}` で実行 |
| Lambdaが `generate-jitconfig -> 403` | PATにAdministration権限が無い | PATの権限に Administration: Read and write を追加 |
| PRをマージしても「処理済み」にならない | GitHubのWebhookが届いていない、署名の不一致（403） | Settings → Webhooks → Recent Deliveries で応答を確認。Secret と `GITHUB_WEBHOOK_SECRET` が同じか確認 |
| apply が失敗する（Backlogに「反映に失敗」） | `TF_STATE_BUCKET` 未設定、タスクロールのS3権限不足、DatabricksのPATの権限不足 | Actionsのログで原因を直し、Lambdaのテストで `{"runner_only": true}` を実行してから、失敗したジョブを Re-run |
| 「ステータス「処理中」がプロジェクトにありません」 | プロジェクトでステータス名を変えている | リポジトリ変数 `BACKLOG_STATUS_*` とLambdaの `SKIP_STATUSES` を実際の名前に合わせる |

## 本番への切り替え（検証が終わったら）

- [ ] 自動型Bの認証を、Teamプランに連携したConsole組織のAPIキーに切り替える（Secrets に `ANTHROPIC_API_KEY` を登録し、Variables の `CLAUDE_AUTH_MODE` を `apikey` に変更）
- [ ] Consoleで自動化専用ワークスペースを作り、月の支出上限を設定する
- [ ] 検証用の `CLAUDE_CODE_OAUTH_TOKEN` をGitHubから削除する
- [ ] DatabricksのPATをサービスプリンシパルの認証に切り替える
- [ ] Lambdaの `GITHUB_TOKEN` と `GITHUB_WEBHOOK_SECRET` をSecrets Managerに移す
- [ ] LambdaのPATをGitHub Appに切り替える（Administration権限を個人のトークンに持たせないため）
- [ ] ランナーのイメージを月1回更新する仕組みを作る（`build-and-push.sh` の定期実行など）
- [ ] PRに `terraform plan` の結果を載せ、レビュアーが変更内容を確認してからマージできるようにする
- [ ] mainブランチを保護し、レビュアー1名の承認をマージの条件にする（Settings → Branches）

## Duet連携（構想：まだモデルが固定（Opus5.5）のため、使用量の消費が見合わず）

Claude Duetを入口に加え、申請の検知からマージ後の通知までを自動で回す構想です。人が行うのはPRの承認だけになります。.tf の作成は従来どおり `scripts/core` が行うため、同じ申請からは同じ .tf ができます。

### 役割分担

| 担当 | 役割 | 動くタイミング |
| --- | --- | --- |
| Claude Duet | 未対応の申請と承認済みPRを探し、MCPサーバーのツールを呼ぶ。マージ済みなのに「処理済み」になっていない課題を見回る | 数時間おき |
| MCPサーバー（AWS） | Backlogの読み書き、`scripts/core` の実行、PR作成、マージ前の確認 | Duetから呼ばれたとき |
| GitHub Actions | apply、ブランチ削除、結果の通知、課題の状態と担当者の変更 | マージ直後 |

### 処理の流れ

1. Duetが `list_pending_requests` で「未対応」の申請を見つける
2. `create_pr_for_request` が `scripts/core` で検証・.tf 作成・PR作成を行い、課題を「処理中」にする
3. レビュアーがPRを承認する（人の作業はここだけ）
4. Duetが `list_approved_prs` で承認済みPRを見つけ、`merge_pr` を呼ぶ
5. マージをきっかけにActionsがapplyを実行する
   - 成功：Backlogにコメント、状態を「処理済み」に、担当者を申請者に変更、ブランチを削除
   - 失敗：Slackで管理者に通知、Backlogにコメント、状態は「処理中」のまま
6. 申請者が結果を確認し、「完了」にする

### MCPサーバーのツール

| ツール | 内容 |
| --- | --- |
| `list_pending_requests` | 課題種別「Databricksユーザー申請」で状態が「未対応」の課題一覧を返す |
| `get_request` | 課題から名前・メールアドレス・グループを読み取る |
| `create_pr_for_request` | `scripts/core` を呼び、検証・.tf 作成・PR作成を行う |
| `update_issue_status` | 課題の状態を更新し、コメントを残す |
| `list_approved_prs` | 承認済みで未マージのPR一覧を返す |
| `merge_pr` | 承認とCIの結果をサーバー側で確かめてからマージする |

### 構成と権限

- ホスト先：AWS（Lambda または Fargate）。ClaudeはAnthropicのクラウドから接続するため、インターネットから届くHTTPSのURLが必要です。
- 公式の `backlog-mcp-server` はローカル実行が前提のため、HTTPで呼べる形にして使うか、上のツールを自作します。
- Claudeへの登録：組織のオーナーがカスタムコネクタとして追加し、各メンバーが自分で接続します。
- Backlog：Duet用の連携専用ユーザー（例：automation-bot）を作り、対象プロジェクトだけに一般ユーザー権限で参加させます。APIキーはSecrets Managerに置きます。Lambda用とユーザーを分けると、どちらの経路で処理されたかを履歴で区別できます。
- GitHub：ブランチ保護で「承認1件以上」をマージの条件にし、`merge_pr` の確認と合わせて二重の歯止めにします。

### 運用上の注意

- Duetの確認は数時間おきのため、申請から処理開始まで時間がかかります。急ぎの申請にはWebhook（自動型A・B）を併用します。
- 失敗の通知はActionsから送ります。Duetに任せると、管理者が気づくのが数時間遅れます。
- マージは重要な操作のため、Duetは実行前に確認を求めます。確認を省く場合はDuetの「Rules」に登録します。最初の数週間は確認ありで運用します。
- Duetの利用量はClaudeのプランの上限と共有です。
- Backlog上の操作はすべて連携専用ユーザーの名前で残るため、コメントに「Duetにより処理、PR #番号」を残します。

### 未決事項

- [ ] Backlogのプランで連携専用ユーザーを追加できるか
- [ ] マージ後にapplyが失敗したとき、誰がどう直すか
- [ ] MCPサーバーの認証方式（OAuth、APIキー、IP制限）
