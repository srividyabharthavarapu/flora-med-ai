variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "name" {
  type    = string
  default = "flora-medica"
}

variable "vpc_cidr" {
  type    = string
  default = "10.0.0.0/16"
}

variable "cluster_version" {
  type    = string
  default = "1.31"
}

# Free-tier friendly defaults. t3.medium is NOT free-tier; t3.small is the
# smallest that reliably runs the agent + system pods. Scale up for real load.
variable "node_instance_types" {
  type    = list(string)
  default = ["t3.small"]
}

variable "node_desired_size" {
  type    = number
  default = 2
}

variable "node_min_size" {
  type    = number
  default = 2
}

variable "node_max_size" {
  type    = number
  default = 4
}

variable "rds_instance_class" {
  type    = string
  default = "db.t4g.micro" # free-tier eligible
}

variable "rds_allocated_storage" {
  type    = number
  default = 20
}

variable "db_name" {
  type    = string
  default = "floramedica"
}

variable "db_username" {
  type    = string
  default = "floramedica"
}

# Your DeepSeek API key. Pass via TF_VAR_deepseek_api_key or a *.auto.tfvars that
# is gitignored — never commit it.
variable "deepseek_api_key" {
  type      = string
  sensitive = true
}

# Hostname the agent is served on (used by the ALB Ingress + Cognito callback).
variable "agent_hostname" {
  type    = string
  default = "flora.example.com"
}

# ACM certificate ARN for the agent hostname (HTTPS on the ALB). Create/import
# separately, or let cognito.tf create a user-pool domain and bring your own cert.
variable "acm_certificate_arn" {
  type    = string
  default = ""
}

# Email addresses of the few org members who may use the agent. They are created
# in the Cognito pool and added to the "flora-users" group.
variable "allowed_user_emails" {
  type    = list(string)
  default = []
}

# GitHub repo ("owner/name") allowed to assume the keyless CI role for ECR push.
# Leave empty to skip creating the GitHub OIDC provider and CI role.
variable "github_repo" {
  type    = string
  default = ""
}
