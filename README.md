# Flora Medica

I built Flora Medica as a personal project to explore a source-grounded,
flower-remedy information assistant. It combines retrieval-augmented generation
(RAG), the Model Context Protocol (MCP), and the **DeepSeek** API, with a
FastAPI service that can run locally or on **Amazon EKS**.

The project also includes optional **Cognito** authentication, **IRSA** for
workload identity, and observability with **Prometheus, Grafana, and OpenTelemetry**.
It is an educational software project, not medical advice or a substitute for
professional care.

```
flora-medica/
├── agent/            # Python FastAPI agent and browser chat UI
│   ├── app/          #   main.py, agent.py, llm.py, auth.py, observability.py
│   │   ├── static/   #   browser chat interface
│   │   ├── rag/      #   fastembed embeddings + pgvector store + ingestion
│   │   └── mcp/      #   MCP client (calls tools) + MCP server (exposes the KB)
│   ├── Dockerfile
│   └── requirements.txt
├── k8s/              # Deployment, SA (IRSA), RBAC, Ingress (ALB+Cognito), HPA…
├── observability/    # OpenTelemetry Collector
├── terraform/        # VPC, EKS, IRSA, ECR, RDS(pgvector), Secrets, Cognito, Helm, CI role
├── local/            # prometheus + grafana config, e2e.sh smoke test
├── docker-compose.yml# local end-to-end stack
├── .github/workflows/# CI: lint, build, e2e, keyless ECR push
└── README.md
```

## Architecture

```
            Cognito user pool (few org members, invite-only, MFA)
                     │  OIDC
             ┌───────▼────────┐
  user  ───► │   ALB Ingress  │  authenticates at the edge
             └───────┬────────┘
                     │ (only authenticated traffic)
             ┌───────▼────────────────────────────────┐
             │  flora-medica pod (EKS, non-root)       │
             │   FastAPI  ── JWT re-check (defense-in-depth)
             │     ├─ RAG  ─────► RDS Postgres (pgvector)
             │     ├─ LLM  ─────► DeepSeek API
             │     └─ MCP  ─────► external tool servers / exposes /mcp
             │   ServiceAccount ⇄ IRSA role ─► Secrets Manager (DeepSeek key, DB pw)
             │   /metrics ─► Prometheus   traces ─► OTel Collector ─► Tempo/Grafana
             └─────────────────────────────────────────┘
```

## What I built

I built the FastAPI agent, the RAG ingestion and retrieval path, the MCP
integration, and the Terraform/Kubernetes deployment configuration. The AWS
resources are not created automatically: deployment commands below run in your
own AWS account and may incur charges.

For local development, you need Docker with Compose v2. For AWS deployment,
you also need AWS CLI credentials, Terraform (>= 1.6), `kubectl`, and a domain
name with an ACM certificate in the target AWS region.

## 1. Provision infrastructure (Terraform)

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your region, DeepSeek key, allowed emails,
# hostname, and ACM certificate ARN. Never commit this file.
terraform init
terraform plan
terraform apply
```

This creates: VPC, EKS cluster (with OIDC for IRSA), node group, ECR repo, RDS
Postgres, Secrets Manager entries, the Cognito user pool + users, and the Helm
add-ons (Load Balancer Controller, External Secrets Operator, kube-prometheus-stack,
Tempo).

The Terraform default EKS version is `1.35`. Check the current EKS version
availability in your region before applying. Terraform state is local by
default; configure a protected remote backend before collaborating or using
this for production.

Grab the outputs — you need them in the manifests:

```bash
terraform output
```

## 2. Build and push the image

```bash
cd ../agent
aws ecr get-login-password --region <REGION> \
  | docker login --username AWS --password-stdin <ECR_URL>
docker build -t <ECR_URL>:v1 .
docker push <ECR_URL>:v1
```

## 3. Wire outputs into the manifests

Replace the `<<< ... >>>` placeholders in `k8s/` with `terraform output` values:

| Placeholder | Terraform output |
| --- | --- |
| `eks.amazonaws.com/role-arn` (serviceaccount.yaml) | `irsa_role_arn` |
| `PG_HOST` (configmap.yaml) | `rds_address` |
| `OIDC_ISSUER` / `OIDC_JWKS_URL` / `OIDC_AUDIENCE` | `oidc_issuer` / `oidc_jwks_url` / `cognito_app_client_id` |
| Ingress Cognito block + cert | `cognito_user_pool_arn`, `cognito_app_client_id`, `cognito_domain`, `acm_certificate_arn` |
| image in `kustomization.yaml` | `ecr_repository_url` + your tag |

## 4. Deploy to the cluster

```bash
aws eks update-kubeconfig --region <REGION> --name flora-medica   # from `configure_kubectl` output
kubectl apply -f ../observability/otel-collector.yaml
kubectl apply -k ../k8s        # namespace, SA/IRSA, RBAC, config, external secret, deploy, svc, ingress, hpa, netpol, servicemonitor
kubectl -n flora-medica rollout status deploy/flora-medica
```

The ALB takes a minute to come up: `kubectl -n flora-medica get ingress`.

## 5. Seed the knowledge base

```bash
# get a token for one of the Cognito users, then:
curl -X POST https://<AGENT_HOSTNAME>/v1/ingest \
  -H "Authorization: Bearer <JWT>" -H "Content-Type: application/json" \
  -d @- <<'JSON'
{"source":"sample_remedies.md","text":"...paste agent/data/sample_remedies.md..."}
JSON
```

## 6. Chat

```bash
curl -X POST https://<AGENT_HOSTNAME>/v1/chat \
  -H "Authorization: Bearer <JWT>" -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"What flower helps with sleeplessness?"}]}'
```

## Identity management summary

- **People →** Amazon Cognito user pool (invite-only, MFA-capable). The ALB
  enforces OIDC login; the app re-validates the JWT and checks group membership
  (`flora-users`). Add/remove people via `allowed_user_emails` in Terraform.
- **Agent → cloud:** IRSA. The pod's `ServiceAccount` is federated to an IAM
  role (via the EKS OIDC provider) scoped to read only its two Secrets Manager
  secrets. No static AWS keys in the cluster.
- **Agent → k8s:** a dedicated `ServiceAccount` + a least-privilege `Role`
  limited to its own ConfigMap/Secret.

## Observability

- **Metrics:** `/metrics` on the pod, scraped by Prometheus via the
  `ServiceMonitor`. Custom metrics: `flora_chat_requests_total`,
  `flora_chat_latency_seconds`, `flora_llm_latency_seconds`, `flora_rag_hits`,
  `flora_tool_calls_total`.
- **Traces:** OTLP → OpenTelemetry Collector → Tempo. FastAPI, HTTPX and
  SQLAlchemy are auto-instrumented; the agent adds spans for retrieve/llm/tool.
- **Dashboards:** Grafana (from kube-prometheus-stack).
  `kubectl -n observability port-forward svc/kube-prometheus-stack-grafana 3000:80`

## Run locally

Docker Compose starts Postgres with pgvector, the agent, Jaeger, Prometheus,
and Grafana. Local OIDC and outbound MCP servers are disabled.

```bash
cd /path/to/flora-medica

# Optional: enter the key at a hidden prompt to enable the chat test.
# Omit these three lines to test readiness and ingestion without chat.
read -rsp 'DeepSeek API key: ' DEEPSEEK_API_KEY
printf '\n'
export DEEPSEEK_API_KEY

docker compose up --build -d
./local/e2e.sh
```

Run the commands in the same terminal so Compose and the smoke test can both
read the exported key. The smoke test checks readiness, ingests the sample
knowledge base, and makes a chat request when a key is set. Verify that a
grounded chat response includes a citation; a successful HTTP response alone
does not guarantee retrieval quality.

| Service | URL |
| --- | --- |
| Flora Medica chat | http://localhost:8080/ |
| Agent API (Swagger) | http://localhost:8080/docs |
| Agent readiness | http://localhost:8080/readyz |
| Jaeger (traces) | http://localhost:16686 |
| Prometheus | http://localhost:9090 |
| Grafana (local credentials: admin/admin) | http://localhost:3000 |
| PostgreSQL from host | `localhost:5433` |

The browser chat is served at `/` and displays citations returned by the API.
Conversation history is kept in page memory only. Local Compose disables OIDC;
before deploying the browser UI behind Cognito, connect its sign-in flow to the
API's bearer-token authentication. Stop the services with `docker compose down`;
use `docker compose down -v` only when you also want to delete the local
database volume and its data.

### Run just the app (no containers)

```bash
cd agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # OIDC_ENABLED=false, point PG_* at a local postgres
docker run -d -e POSTGRES_PASSWORD=floramedica -e POSTGRES_USER=floramedica \
  -e POSTGRES_DB=floramedica -p 5432:5432 pgvector/pgvector:pg16
uvicorn app.main:app --reload --port 8080
```

## CI/CD (GitHub Actions)

`.github/workflows/ci.yml` runs checks on pushes and pull requests to `main` or
`master`, and on `v*` tags:

1. **lint** — `ruff`, `compileall`, and `terraform fmt -check`.
2. **build-and-e2e** — builds the image, brings up the compose stack, and runs
   `local/e2e.sh` (the chat step runs only if the `DEEPSEEK_API_KEY` secret exists).
3. **push** — on `main`, `master`, and `v*` tags, assumes an AWS role via **GitHub OIDC**
   (keyless) and pushes the image to ECR as `:<sha>` and `:latest`.

Enable the keyless push once:

```bash
# 1. Set github_repo = "owner/flora-medica" in terraform.tfvars, then:
terraform -chdir=terraform apply
terraform -chdir=terraform output cicd_role_arn
# 2. In the GitHub repo add Actions *variables*:
#      AWS_ROLE_ARN   = <cicd_role_arn>
#      AWS_REGION     = <your region>
#      ECR_REPOSITORY = flora-medica
# 3. (optional) add Actions *secret* DEEPSEEK_API_KEY to exercise /v1/chat in CI.
```

To publish this local repository, create an empty GitHub repository, add it as
`origin`, then push your current branch:

```bash
git remote add origin https://github.com/<YOUR_GITHUB_USERNAME>/flora-medica.git
git push -u origin master
```

Before pushing, check `git status` and confirm no `.env`, `terraform.tfvars`,
Terraform state, or credentials are staged. The repository ignores those
local files. Terraform's provider lock file is intentionally not ignored so
you can commit it after running `terraform init`.

## AWS cost

EKS control plane, NAT Gateway, and RDS incur charges; this deployment is not
covered by the AWS Free Tier. Defaults use a single NAT, `t3.small` nodes, and
`db.t4g.micro` to limit—but not eliminate—costs. Review the Terraform plan and
your AWS pricing before applying. Run `terraform destroy` when you are done
experimenting.

> Medical disclaimer: this app provides educational information about
> flower-based remedies and is not a substitute for professional medical advice.
