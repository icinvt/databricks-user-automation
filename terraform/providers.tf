# Databricks ワークスペースへの接続設定。
# 認証情報はコードに書かず、環境変数 DATABRICKS_HOST / DATABRICKS_TOKEN で渡します。
terraform {
  required_version = ">= 1.6"
  required_providers {
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.0"
    }
  }
  # 本番運用に進むときは、state を S3 などのリモートに置く設定（backend）を追加します。
}

provider "databricks" {}
