# Backlog DBX-5 から自動生成（手で編集しないこと）
resource "databricks_user" "u_toshiyuki_nishida_example_com" {
  user_name    = "toshiyuki.nishida@example.com"
  display_name = "西田敏行"
}

data "databricks_group" "u_toshiyuki_nishida_example_com__data_engineers" {
  display_name = "data-engineers"
}

resource "databricks_group_member" "u_toshiyuki_nishida_example_com__data_engineers" {
  group_id  = data.databricks_group.u_toshiyuki_nishida_example_com__data_engineers.id
  member_id = databricks_user.u_toshiyuki_nishida_example_com.id
}

data "databricks_group" "u_toshiyuki_nishida_example_com__analysts" {
  display_name = "analysts"
}

resource "databricks_group_member" "u_toshiyuki_nishida_example_com__analysts" {
  group_id  = data.databricks_group.u_toshiyuki_nishida_example_com__analysts.id
  member_id = databricks_user.u_toshiyuki_nishida_example_com.id
}
