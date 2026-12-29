# ---- DeepSeek API key ----
resource "aws_secretsmanager_secret" "deepseek" {
  name                    = "${var.name}/deepseek"
  description             = "DeepSeek API key for the Flora Medica agent"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "deepseek" {
  secret_id     = aws_secretsmanager_secret.deepseek.id
  secret_string = jsonencode({ api_key = var.deepseek_api_key })
}

# ---- RDS master password (generated, never printed) ----
resource "random_password" "db" {
  length  = 24
  special = false
}

resource "aws_secretsmanager_secret" "rds" {
  name                    = "${var.name}/rds"
  description             = "Postgres password for the Flora Medica agent"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "rds" {
  secret_id = aws_secretsmanager_secret.rds.id
  secret_string = jsonencode({
    username = var.db_username
    password = random_password.db.result
    host     = module.rds.db_instance_address
    port     = 5432
    dbname   = var.db_name
  })
}
