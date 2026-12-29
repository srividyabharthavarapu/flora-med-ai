# ============================================================================
# Identity management for PEOPLE: a Cognito user pool restricts the agent to a
# few named org members. The ALB authenticates every request against this pool.
# ============================================================================
resource "aws_cognito_user_pool" "this" {
  name = var.name

  admin_create_user_config {
    allow_admin_create_user_only = true # no self sign-up; invite only
  }

  password_policy {
    minimum_length    = 12
    require_lowercase = true
    require_uppercase = true
    require_numbers   = true
    require_symbols   = true
  }

  mfa_configuration = "OPTIONAL"
  software_token_mfa_configuration {
    enabled = true
  }

  auto_verified_attributes = ["email"]
}

resource "aws_cognito_user_pool_domain" "this" {
  domain       = var.name
  user_pool_id = aws_cognito_user_pool.this.id
}

resource "aws_cognito_user_pool_client" "alb" {
  name                                 = "${var.name}-alb"
  user_pool_id                         = aws_cognito_user_pool.this.id
  generate_secret                      = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email", "profile"]
  allowed_oauth_flows_user_pool_client = true
  supported_identity_providers         = ["COGNITO"]

  callback_urls = ["https://${var.agent_hostname}/oauth2/idpresponse"]
  logout_urls   = ["https://${var.agent_hostname}"]

  explicit_auth_flows = ["ALLOW_USER_SRP_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
}

# The group that the agent's JWT check allows (OIDC_ALLOWED_GROUPS=flora-users).
resource "aws_cognito_user_group" "users" {
  name         = "flora-users"
  user_pool_id = aws_cognito_user_pool.this.id
  description  = "Org members permitted to use the Flora Medica agent"
}

# Invite the named org members and put them in the group.
resource "aws_cognito_user" "members" {
  for_each     = toset(var.allowed_user_emails)
  user_pool_id = aws_cognito_user_pool.this.id
  username     = each.value

  attributes = {
    email          = each.value
    email_verified = "true"
  }
}

resource "aws_cognito_user_in_group" "members" {
  for_each     = toset(var.allowed_user_emails)
  user_pool_id = aws_cognito_user_pool.this.id
  group_name   = aws_cognito_user_group.users.name
  username     = aws_cognito_user.members[each.value].username
}
