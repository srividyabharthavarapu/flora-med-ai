output "aws_region" {
  value = var.aws_region
}

output "cluster_name" {
  value = module.eks.cluster_name
}

output "configure_kubectl" {
  description = "Run this to point kubectl at the cluster"
  value       = "aws eks update-kubeconfig --region ${var.aws_region} --name ${module.eks.cluster_name}"
}

output "ecr_repository_url" {
  value = aws_ecr_repository.agent.repository_url
}

output "irsa_role_arn" {
  description = "Put this in k8s/serviceaccount.yaml (eks.amazonaws.com/role-arn)"
  value       = module.agent_irsa.iam_role_arn
}

output "rds_address" {
  description = "Put this in k8s/configmap.yaml PG_HOST"
  value       = module.rds.db_instance_address
}

output "deepseek_secret_name" {
  value = aws_secretsmanager_secret.deepseek.name
}

output "rds_secret_name" {
  value = aws_secretsmanager_secret.rds.name
}

output "cognito_user_pool_id" {
  value = aws_cognito_user_pool.this.id
}

output "cognito_user_pool_arn" {
  value = aws_cognito_user_pool.this.arn
}

output "cognito_app_client_id" {
  value = aws_cognito_user_pool_client.alb.id
}

output "cognito_domain" {
  value = "${aws_cognito_user_pool_domain.this.domain}.auth.${var.aws_region}.amazoncognito.com"
}

output "oidc_issuer" {
  description = "Put this in k8s/configmap.yaml OIDC_ISSUER"
  value       = "https://cognito-idp.${var.aws_region}.amazonaws.com/${aws_cognito_user_pool.this.id}"
}

output "oidc_jwks_url" {
  value = "https://cognito-idp.${var.aws_region}.amazonaws.com/${aws_cognito_user_pool.this.id}/.well-known/jwks.json"
}
