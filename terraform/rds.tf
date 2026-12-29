# Postgres with the pgvector extension (supported on RDS PG >= 15).
resource "aws_security_group" "rds" {
  name_prefix = "${var.name}-rds-"
  description = "Allow Postgres from the EKS node security group only"
  vpc_id      = module.vpc.vpc_id

  ingress {
    description     = "Postgres from EKS nodes"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [module.eks.node_security_group_id]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  lifecycle {
    create_before_destroy = true
  }
}

module "rds" {
  source  = "terraform-aws-modules/rds/aws"
  version = "~> 6.10"

  identifier = var.name

  engine               = "postgres"
  engine_version       = "16"
  family               = "postgres16"
  major_engine_version = "16"
  instance_class       = var.rds_instance_class
  allocated_storage    = var.rds_allocated_storage
  storage_encrypted    = true

  db_name                     = var.db_name
  username                    = var.db_username
  password                    = random_password.db.result
  port                        = 5432
  manage_master_user_password = false

  multi_az               = false
  vpc_security_group_ids = [aws_security_group.rds.id]
  db_subnet_group_name   = module.vpc.database_subnet_group_name
  create_db_subnet_group = false

  backup_retention_period = 7
  deletion_protection     = false
  skip_final_snapshot     = true

  # pgvector must be created by the app (CREATE EXTENSION) — handled in
  # rag/vectorstore.init_schema(). RDS allows `vector` in shared_preload is not
  # required; the extension is created at runtime by the floramedica user.
}
