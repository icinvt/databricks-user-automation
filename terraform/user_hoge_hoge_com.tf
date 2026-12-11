# Backlog DBX-1 から自動生成（手で編集しないこと）
resource "databricks_user" "u_hoge_hoge_com" {
  user_name    = "hoge@hoge.com"
  display_name = "foo bar"
}

data "databricks_group" "u_hoge_hoge_com__data_engineers" {
  display_name = "data-engineers"
}

resource "databricks_group_member" "u_hoge_hoge_com__data_engineers" {
  group_id  = data.databricks_group.u_hoge_hoge_com__data_engineers.id
  member_id = databricks_user.u_hoge_hoge_com.id
}
