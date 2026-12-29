# ============================================================================
# Cloud identity management for the agent and supporting controllers (IRSA).
# Each Kubernetes ServiceAccount is federated to a dedicated IAM role through
# the EKS OIDC provider. No long-lived AWS keys exist anywhere in the cluster.
# ============================================================================

# ---- 1. The agent itself: read only its own secrets in Secrets Manager ----
data "aws_iam_policy_document" "agent_secrets" {
  statement {
    sid    = "ReadAgentSecrets"
    effect = "Allow"
    actions = [
      "secretsmanager:GetSecretValue",
      "secretsmanager:DescribeSecret",
    ]
    resources = [
      aws_secretsmanager_secret.deepseek.arn,
      aws_secretsmanager_secret.rds.arn,
    ]
  }
}

resource "aws_iam_policy" "agent_secrets" {
  name   = "${var.name}-agent-secrets"
  policy = data.aws_iam_policy_document.agent_secrets.json
}

module "agent_irsa" {
  source  = "terraform-aws-modules/iam/aws//modules/iam-role-for-service-accounts-eks"
  version = "~> 5.48"

  role_name = "${var.name}-irsa"

  oidc_providers = {
    main = {
      provider_arn               = module.eks.oidc_provider_arn
      namespace_service_accounts = ["flora-medica:flora-medica"]
    }
  }

  role_policy_arns = {
    secrets = aws_iam_policy.agent_secrets.arn
  }
}

# ---- 2. AWS Load Balancer Controller (creates the Cognito-auth ALB) ----
module "alb_controller_irsa" {
  source  = "terraform-aws-modules/iam/aws//modules/iam-role-for-service-accounts-eks"
  version = "~> 5.48"

  role_name                              = "${var.name}-alb-controller"
  attach_load_balancer_controller_policy = true

  oidc_providers = {
    main = {
      provider_arn               = module.eks.oidc_provider_arn
      namespace_service_accounts = ["kube-system:aws-load-balancer-controller"]
    }
  }
}

# ---- 3. External Secrets Operator (syncs Secrets Manager -> K8s Secret) ----
data "aws_iam_policy_document" "external_secrets" {
  statement {
    effect    = "Allow"
    actions   = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
    resources = ["arn:aws:secretsmanager:${var.aws_region}:*:secret:${var.name}/*"]
  }
}

resource "aws_iam_policy" "external_secrets" {
  name   = "${var.name}-external-secrets"
  policy = data.aws_iam_policy_document.external_secrets.json
}

module "external_secrets_irsa" {
  source  = "terraform-aws-modules/iam/aws//modules/iam-role-for-service-accounts-eks"
  version = "~> 5.48"

  role_name = "${var.name}-external-secrets"

  oidc_providers = {
    main = {
      provider_arn               = module.eks.oidc_provider_arn
      namespace_service_accounts = ["external-secrets:external-secrets"]
    }
  }

  role_policy_arns = {
    es = aws_iam_policy.external_secrets.arn
  }
}
