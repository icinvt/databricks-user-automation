#!/usr/bin/env bash
# ランナーのイメージをビルドして ECR に push する。
# 使い方: bash infra/runner-fargate/build-and-push.sh
# 必要なもの: Docker、AWS CLI（aws configure 済み）、jq
# GitHub はランナーの古いバージョンを受け付けなくなるため、月に1回は再実行してください。
set -euo pipefail

REGION="${AWS_REGION:-ap-northeast-1}"
REPO_NAME="${ECR_REPO:-dbx-gh-runner}"
ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
REGISTRY="${ACCOUNT_ID}.dkr.ecr.${REGION}.amazonaws.com"

RUNNER_VERSION="$(curl -fsSL https://api.github.com/repos/actions/runner/releases/latest | jq -r .tag_name | sed 's/^v//')"
echo "actions-runner version: ${RUNNER_VERSION}"

# ECR リポジトリが無ければ作る
aws ecr describe-repositories --region "$REGION" --repository-names "$REPO_NAME" >/dev/null 2>&1 \
  || aws ecr create-repository --region "$REGION" --repository-name "$REPO_NAME" >/dev/null

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"

cd "$(dirname "$0")"
docker build --platform linux/amd64 \
  --build-arg RUNNER_VERSION="$RUNNER_VERSION" \
  -t "${REGISTRY}/${REPO_NAME}:latest" \
  -t "${REGISTRY}/${REPO_NAME}:${RUNNER_VERSION}" .
docker push "${REGISTRY}/${REPO_NAME}:latest"
docker push "${REGISTRY}/${REPO_NAME}:${RUNNER_VERSION}"

echo
echo "push 完了: ${REGISTRY}/${REPO_NAME}:latest"
