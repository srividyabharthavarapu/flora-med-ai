# ============================================================================
# Keyless CI: a GitHub Actions OIDC provider + an IAM role the workflow assumes
# to push images to ECR. No long-lived AWS access keys in GitHub secrets.
# Enabled only when `github_repo` is set (e.g. "my-org/flora-medica").
# ============================================================================

data "tls_certificate" "github" {
  count = var.github_repo == "" ? 0 : 1
  url   = "https://token.actions.githubusercontent.com/.well-known/openid-configuration"
}

resource "aws_iam_openid_connect_provider" "github" {
  count           = var.github_repo == "" ? 0 : 1
  url             = "https://token.actions.githubusercontent.com"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = [data.tls_certificate.github[0].certificates[0].sha1_fingerprint]
}

data "aws_iam_policy_document" "cicd_assume" {
  count = var.github_repo == "" ? 0 : 1
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github[0].arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.github_repo}:*"]
    }
  }
}

resource "aws_iam_role" "cicd" {
  count              = var.github_repo == "" ? 0 : 1
  name               = "${var.name}-cicd"
  assume_role_policy = data.aws_iam_policy_document.cicd_assume[0].json
}

data "aws_iam_policy_document" "cicd_ecr" {
  count = var.github_repo == "" ? 0 : 1
  statement {
    sid       = "EcrAuth"
    effect    = "Allow"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid    = "EcrPush"
    effect = "Allow"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:CompleteLayerUpload",
      "ecr:InitiateLayerUpload",
      "ecr:PutImage",
      "ecr:UploadLayerPart",
      "ecr:BatchGetImage",
      "ecr:GetDownloadUrlForLayer",
    ]
    resources = [aws_ecr_repository.agent.arn]
  }
}

resource "aws_iam_role_policy" "cicd_ecr" {
  count  = var.github_repo == "" ? 0 : 1
  name   = "${var.name}-cicd-ecr"
  role   = aws_iam_role.cicd[0].id
  policy = data.aws_iam_policy_document.cicd_ecr[0].json
}

output "cicd_role_arn" {
  description = "Set as GitHub Actions repo variable AWS_ROLE_ARN"
  value       = var.github_repo == "" ? "" : aws_iam_role.cicd[0].arn
}
