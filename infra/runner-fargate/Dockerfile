# GitHub Actions のセルフホストランナー（Fargate で 1 ジョブだけ実行して終了する）
# ビルドは build-and-push.sh を使ってください（最新のランナーのバージョンを自動で入れます）。
FROM ubuntu:24.04

# actions-runner のバージョン（例: 2.330.0）。build-and-push.sh が最新を渡す
ARG RUNNER_VERSION
ENV DEBIAN_FRONTEND=noninteractive

# 基本ツール
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl git gnupg jq python3 unzip \
 && rm -rf /var/lib/apt/lists/*

# GitHub CLI と Terraform（生成コードの fmt チェック用）
RUN install -d -m 0755 /etc/apt/keyrings \
 && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg -o /etc/apt/keyrings/githubcli.gpg \
 && echo "deb [signed-by=/etc/apt/keyrings/githubcli.gpg] https://cli.github.com/packages stable main" > /etc/apt/sources.list.d/github-cli.list \
 && curl -fsSL https://apt.releases.hashicorp.com/gpg | gpg --dearmor -o /etc/apt/keyrings/hashicorp.gpg \
 && echo "deb [signed-by=/etc/apt/keyrings/hashicorp.gpg] https://apt.releases.hashicorp.com noble main" > /etc/apt/sources.list.d/hashicorp.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends gh terraform \
 && rm -rf /var/lib/apt/lists/*

# ランナー本体（root で依存ライブラリを入れてから、専用ユーザーに渡す）
RUN test -n "$RUNNER_VERSION" || (echo "RUNNER_VERSION を --build-arg で指定してください" && exit 1)
RUN useradd -m -s /bin/bash runner
WORKDIR /home/runner/actions-runner
RUN curl -fsSL -o runner.tgz \
      "https://github.com/actions/runner/releases/download/v${RUNNER_VERSION}/actions-runner-linux-x64-${RUNNER_VERSION}.tar.gz" \
 && tar xzf runner.tgz && rm runner.tgz \
 && ./bin/installdependencies.sh \
 && rm -rf /var/lib/apt/lists/* \
 && chown -R runner:runner /home/runner

COPY --chmod=755 entrypoint.sh /entrypoint.sh

# Claude Code（自動型Bで使用）は runner ユーザーに入れる
USER runner
RUN curl -fsSL https://claude.ai/install.sh | bash
ENV PATH=/home/runner/.local/bin:$PATH

ENTRYPOINT ["/entrypoint.sh"]
