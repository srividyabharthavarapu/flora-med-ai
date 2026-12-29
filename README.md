# Flora Medica — Flower-Based Medicine Agent

A production-shaped AI agent for a flower-based medicine app. It answers
questions grounded in a curated knowledge base (RAG), can call external tools
(MCP), reasons with the **DeepSeek** LLM, and runs as a pod on your own **Amazon
EKS** cluster. Access is limited to a few named org members, identity is managed
with **Cognito** (people) and **IRSA** (the agent), and it is fully observable
with **Prometheus + Grafana + OpenTelemetry**.

```
flora-medica/
├── agent/            # Python FastAPI agent (DeepSeek + RAG + MCP + auth + OTel)
│   ├── app/          #   main.py, agent.py, llm.py, auth.py, observability.py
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

## What I generated vs. what you run

I generated all the code and infra-as-code. **You** run the AWS/`kubectl`
commands below from a machine with your AWS credentials — I cannot provision
live cloud resources or deploy running pods from here.

Prerequisites: `awscli`, `terraform` (>= 1.6), `kubectl`, `docker`, and
(optionally) `kustomize`, all authenticated to your free AWS account.

## 1. Provision infrastructure (Terraform)

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars   # fill in region, DeepSeek key, emails, hostname, ACM
terraform init
terraform apply
```

This creates: VPC, EKS cluster (with OIDC for IRSA), node group, ECR repo, RDS
Postgres, Secrets Manager entries, the Cognito user pool + users, and the Helm
add-ons (Load Balancer Controller, External Secrets Operator, kube-prometheus-stack,
Tempo).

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

## Local end-to-end testing (docker-compose)

The whole stack — Postgres+pgvector, the agent, Jaeger (traces), Prometheus and
Grafana — runs locally with one command. Auth and MCP are disabled locally.

```bash
export DEEPSEEK_API_KEY=sk-your-key   # optional; /v1/chat only works with it
docker compose up --build             # from the repo root
./local/e2e.sh                        # waits for readiness, ingests the seed KB, runs a chat turn
```

| Service | URL |
| --- | --- |
| Agent API (Swagger) | http://localhost:8080/docs |
| Jaeger (traces) | http://localhost:16686 |
| Prometheus | http://localhost:9090 |
| Grafana (admin/admin) | http://localhost:3000 |

`./local/e2e.sh` verifies health, ingests `agent/data/sample_remedies.md`, lists
the agent's MCP tools, and (if `DEEPSEEK_API_KEY` is set) runs a grounded chat
turn. Tear down with `docker compose down -v`.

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

`.github/workflows/ci.yml` runs on every push/PR:

1. **lint** — `ruff`, `compileall`, and `terraform fmt -check`.
2. **build-and-e2e** — builds the image, brings up the compose stack, and runs
   `local/e2e.sh` (the chat step runs only if the `DEEPSEEK_API_KEY` secret exists).
3. **push** — on `main` and `v*` tags, assumes an AWS role via **GitHub OIDC**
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

## Cost note (free account)

EKS control plane (~$0.10/hr), NAT gateway, and RDS run beyond the always-free
tier. Defaults use a single NAT, `t3.small` nodes, and `db.t4g.micro` to keep
costs low. Run `terraform destroy` when you are done experimenting.

> Medical disclaimer: this app provides educational information about
> flower-based remedies and is not a substitute for professional medical advice.
