# Backlog DBX-2 から自動生成（手で編集しないこと）
resource "databricks_user" "u_taro_yamada_example_com" {
  user_name    = "taro.yamada@example.com"
  display_name = "山田太郎"
}

data "databricks_group" "u_taro_yamada_example_com__data_engineers" {
  display_name = "data-engineers"
}

resource "databricks_group_member" "u_taro_yamada_example_com__data_engineers" {
  group_id  = data.databricks_group.u_taro_yamada_example_com__data_engineers.id
  member_id = databricks_user.u_taro_yamada_example_com.id
}
