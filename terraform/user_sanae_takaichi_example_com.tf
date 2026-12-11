# Backlog DBX-4 から自動生成（手で編集しないこと）
resource "databricks_user" "u_sanae_takaichi_example_com" {
  user_name    = "sanae.takaichi@example.com"
  display_name = "高市早苗"
}

data "databricks_group" "u_sanae_takaichi_example_com__data_engineers" {
  display_name = "data-engineers"
}

resource "databricks_group_member" "u_sanae_takaichi_example_com__data_engineers" {
  group_id  = data.databricks_group.u_sanae_takaichi_example_com__data_engineers.id
  member_id = databricks_user.u_sanae_takaichi_example_com.id
}
