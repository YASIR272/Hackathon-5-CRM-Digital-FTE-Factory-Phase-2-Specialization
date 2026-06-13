# Phase 3: Local to Staging Deployment & Validation Guide

**Status:** Part 1 Complete (Prerequisites, Local K8s, External Accounts)  
**Last Updated:** 2026-05-08  
**Target Audience:** Developers with basic Kubernetes knowledge

This guide walks you through deploying the Phase 3 CRM Digital FTE Factory from local development to a staging environment, preparing for the 24-hour chaos gate validation.

---

## 1. Prerequisites

### Hardware / Cloud Requirements

**Minimum for Local Testing (kind/minikube):**
- 8 GB RAM available for the cluster
- 4 CPU cores
- 20 GB free disk space
- Docker Desktop or Docker Engine installed

**Recommended for Cloud Staging (Production-like):**
- 32+ vCPU total across worker nodes
- 64+ GiB memory total
- 3+ worker nodes (for pod anti-affinity and HA)
- Kubernetes version ≥ 1.28

### Tools Required

Install these tools before proceeding:

```bash
# 1. kubectl (Kubernetes CLI)
# macOS
brew install kubectl

# Linux
curl -LO "https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl"
chmod +x kubectl
sudo mv kubectl /usr/local/bin/

# Windows (PowerShell as Admin)
choco install kubernetes-cli

# Verify
kubectl version --client

# 2. kind (Kubernetes in Docker) - for local testing
# macOS
brew install kind

# Linux
curl -Lo ./kind https://kind.sigs.k8s.io/dl/v0.20.0/kind-linux-amd64
chmod +x ./kind
sudo mv ./kind /usr/local/bin/kind

# Windows
choco install kind

# Verify
kind version

# 3. kustomize (for manifest rendering)
# macOS
brew install kustomize

# Linux
curl -s "https://raw.githubusercontent.com/kubernetes-sigs/kustomize/master/hack/install_kustomize.sh" | bash
sudo mv kustomize /usr/local/bin/

# Windows
choco install kustomize

# Verify
kustomize version

# 4. helm (for observability stack)
# macOS
brew install helm

# Linux
curl https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash

# Windows
choco install kubernetes-helm

# Verify
helm version

# 5. jq (for JSON parsing)
brew install jq  # macOS
sudo apt-get install jq  # Linux
choco install jq  # Windows
```

### Expected Time

- **Local setup (kind):** 30-45 minutes
- **Cloud staging setup:** 1-2 hours (including cluster provisioning)
- **External accounts configuration:** 30-60 minutes
- **Full deployment + validation:** 2-3 hours

---

## 2. Option 1: Quick Local Kubernetes Setup (Recommended for Testing)

This option uses **kind** (Kubernetes in Docker) to create a local cluster that mimics staging behavior.

### Step 2.1: Create a kind Cluster

Create a multi-node cluster configuration:

```bash
# Create kind config file
cat > kind-config.yaml <<EOF
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
name: crm-staging-local
nodes:
  - role: control-plane
    kubeadmConfigPatches:
    - |
      kind: InitConfiguration
      nodeRegistration:
        kubeletExtraArgs:
          node-labels: "ingress-ready=true"
    extraPortMappings:
    - containerPort: 80
      hostPort: 80
      protocol: TCP
    - containerPort: 443
      hostPort: 443
      protocol: TCP
  - role: worker
  - role: worker
  - role: worker
EOF

# Create the cluster (takes 2-3 minutes)
kind create cluster --config kind-config.yaml

# Verify cluster is running
kubectl cluster-info --context kind-crm-staging-local
kubectl get nodes
```

**Expected output:**
```
NAME                              STATUS   ROLES           AGE   VERSION
crm-staging-local-control-plane   Ready    control-plane   2m    v1.28.0
crm-staging-local-worker          Ready    <none>          90s   v1.28.0
crm-staging-local-worker2         Ready    <none>          90s   v1.28.0
crm-staging-local-worker3         Ready    <none>          90s   v1.28.0
```

✅ **Success Criteria:**
- [ ] 4 nodes total (1 control-plane, 3 workers)
- [ ] All nodes in `Ready` status
- [ ] `kubectl cluster-info` shows control plane URL

### Step 2.2: Install Core Dependencies

Install required Kubernetes operators and controllers:

```bash
# 1. Install NGINX Ingress Controller
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/main/deploy/static/provider/kind/deploy.yaml

# Wait for ingress controller to be ready (takes ~60 seconds)
kubectl wait --namespace ingress-nginx \
  --for=condition=ready pod \
  --selector=app.kubernetes.io/component=controller \
  --timeout=90s

# Verify
kubectl get pods -n ingress-nginx

# 2. Install cert-manager (for TLS certificates)
kubectl apply -f https://github.com/cert-manager/cert-manager/releases/download/v1.13.0/cert-manager.yaml

# Wait for cert-manager to be ready
kubectl wait --namespace cert-manager \
  --for=condition=ready pod \
  --selector=app.kubernetes.io/instance=cert-manager \
  --timeout=90s

# Verify
kubectl get pods -n cert-manager

# 3. Install External Secrets Operator (for secret management)
helm repo add external-secrets https://charts.external-secrets.io
helm repo update

helm install external-secrets \
  external-secrets/external-secrets \
  -n external-secrets-system \
  --create-namespace \
  --wait

# Verify
kubectl get pods -n external-secrets-system
```

✅ **Success Criteria:**
- [ ] NGINX Ingress controller pod running in `ingress-nginx` namespace
- [ ] cert-manager pods running in `cert-manager` namespace
- [ ] external-secrets pods running in `external-secrets-system` namespace

### Step 2.3: Install Metrics Server (for HPA)

```bash
# Install metrics-server (required for HorizontalPodAutoscaler)
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml

# Patch for kind (insecure TLS)
kubectl patch deployment metrics-server -n kube-system --type='json' \
  -p='[{"op": "add", "path": "/spec/template/spec/containers/0/args/-", "value": "--kubelet-insecure-tls"}]'

# Wait for metrics-server
kubectl wait --namespace kube-system \
  --for=condition=ready pod \
  --selector=k8s-app=metrics-server \
  --timeout=90s

# Verify (may take 30-60 seconds to collect metrics)
kubectl top nodes
```

✅ **Success Criteria:**
- [ ] `kubectl top nodes` shows CPU/memory usage for all nodes

### Common Errors & Fixes

**Error:** `kind: command not found`  
**Fix:** Install kind using the commands in Prerequisites section.

**Error:** `Cannot connect to the Docker daemon`  
**Fix:** Start Docker Desktop or Docker Engine: `sudo systemctl start docker` (Linux)

**Error:** `Cluster already exists`  
**Fix:** Delete existing cluster: `kind delete cluster --name crm-staging-local`

**Error:** `metrics-server shows "unable to fetch metrics"`  
**Fix:** Wait 60 seconds for metrics collection to start, then retry `kubectl top nodes`

**Error:** Port 80/443 already in use  
**Fix:** Stop services using those ports or modify `extraPortMappings` in kind-config.yaml

---

## 3. External Accounts Configuration

Phase 3 requires three external service accounts. You must configure these **before** deploying the application.

### 3.1: Gmail (Google Workspace + Pub/Sub)

**Purpose:** Inbound email processing via Gmail API and Pub/Sub push notifications.

#### Step 3.1.1: Create Google Cloud Project

```bash
# Install gcloud CLI if not already installed
# macOS: brew install google-cloud-sdk
# Linux: curl https://sdk.cloud.google.com | bash
# Windows: https://cloud.google.com/sdk/docs/install

# Login and create project
gcloud auth login
gcloud projects create crm-phase3-staging --name="CRM Phase 3 Staging"
gcloud config set project crm-phase3-staging

# Enable required APIs
gcloud services enable gmail.googleapis.com
gcloud services enable pubsub.googleapis.com
```

#### Step 3.1.2: Create OAuth 2.0 Credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com/apis/credentials)
2. Select project `crm-phase3-staging`
3. Click **Create Credentials** → **OAuth client ID**
4. Application type: **Web application**
5. Name: `CRM Phase 3 Gmail Integration`
6. Authorized redirect URIs: `http://localhost:8080/oauth2callback` (for initial setup)
7. Click **Create** and download the JSON file as `client_secret.json`

#### Step 3.1.3: Generate Refresh Token

```bash
# Run OAuth flow to get refresh token
# (This opens a browser for authorization)
python3 << 'EOF'
import json
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ['https://www.googleapis.com/auth/gmail.readonly',
          'https://www.googleapis.com/auth/gmail.send']

flow = InstalledAppFlow.from_client_secrets_file(
    'client_secret.json', SCOPES)
creds = flow.run_local_server(port=8080)

print("\n=== SAVE THESE VALUES ===")
print(f"GMAIL_CLIENT_ID: {creds.client_id}")
print(f"GMAIL_CLIENT_SECRET: {creds.client_secret}")
print(f"GMAIL_REFRESH_TOKEN: {creds.refresh_token}")
EOF
```

**⚠️ SECURITY WARNING:** Never commit these credentials to git. Store them in a secure secret manager.

#### Step 3.1.4: Create Pub/Sub Topic and Subscription

```bash
# Create topic for Gmail push notifications
gcloud pubsub topics create gmail-inbound

# Create push subscription (update URL after deployment)
gcloud pubsub subscriptions create gmail-inbound-push \
  --topic=gmail-inbound \
  --push-endpoint=https://YOUR-STAGING-URL/api/gmail/push \
  --ack-deadline=60

# Grant Gmail permission to publish
gcloud pubsub topics add-iam-policy-binding gmail-inbound \
  --member=serviceAccount:gmail-api-push@system.gserviceaccount.com \
  --role=roles/pubsub.publisher

# Verify
gcloud pubsub topics describe gmail-inbound
gcloud pubsub subscriptions describe gmail-inbound-push
```

✅ **Success Criteria:**
- [ ] OAuth refresh token generated
- [ ] Pub/Sub topic `gmail-inbound` created
- [ ] Push subscription `gmail-inbound-push` created
- [ ] Credentials saved securely (NOT in git)

### 3.2: Twilio WhatsApp Sandbox

**Purpose:** Inbound/outbound WhatsApp message handling.

#### Step 3.2.1: Create Twilio Account

1. Sign up at [Twilio](https://www.twilio.com/try-twilio)
2. Verify your email and phone number
3. Navigate to **Console Dashboard**
4. Note your **Account SID** and **Auth Token**

#### Step 3.2.2: Configure WhatsApp Sandbox

```bash
# From Twilio Console:
# 1. Go to Messaging → Try it out → Send a WhatsApp message
# 2. Follow instructions to join sandbox (send "join <keyword>" to sandbox number)
# 3. Note the sandbox number (format: whatsapp:+14155238886)

# Test sandbox access
curl -X POST "https://api.twilio.com/2010-04-01/Accounts/$TWILIO_ACCOUNT_SID/Messages.json" \
  --data-urlencode "From=whatsapp:+14155238886" \
  --data-urlencode "To=whatsapp:+YOUR_PHONE_NUMBER" \
  --data-urlencode "Body=Phase 3 test message" \
  -u "$TWILIO_ACCOUNT_SID:$TWILIO_AUTH_TOKEN"
```

#### Step 3.2.3: Configure Webhook

After deployment, configure the webhook URL in Twilio Console:

1. Go to **Messaging → Settings → WhatsApp sandbox settings**
2. Set **When a message comes in:** `https://YOUR-STAGING-URL/api/whatsapp/webhook`
3. HTTP Method: `POST`
4. Click **Save**

✅ **Success Criteria:**
- [ ] Twilio account created and verified
- [ ] WhatsApp sandbox joined from your phone
- [ ] Test message sent successfully
- [ ] Account SID and Auth Token saved securely

### 3.3: OpenAI API

**Purpose:** LLM-powered agent responses for customer interactions.

#### Step 3.3.1: Create OpenAI Account & API Key

1. Sign up at [OpenAI Platform](https://platform.openai.com/signup)
2. Add payment method (required for API access)
3. Go to [API Keys](https://platform.openai.com/api-keys)
4. Click **Create new secret key**
5. Name: `CRM Phase 3 Staging`
6. Copy the key (starts with `sk-proj-...`)

**⚠️ SECURITY WARNING:** This key provides full API access. Never commit it to git.

#### Step 3.3.2: Set Usage Limits

```bash
# Set daily budget limit (recommended: $50/day for staging)
# Go to: https://platform.openai.com/account/limits
# Set "Monthly budget" to $1500 (covers 30 days at $50/day)
```

#### Step 3.3.3: Test API Access

```bash
# Test authentication and model access
curl https://api.openai.com/v1/models \
  -H "Authorization: Bearer $OPENAI_API_KEY" \
  | jq '.data[0].id'

# Test completion (should return "OK" or similar)
curl https://api.openai.com/v1/chat/completions \
  -H "Authorization: Bearer $OPENAI_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gpt-4o-mini",
    "messages": [{"role": "user", "content": "Reply with OK"}],
    "max_tokens": 5
  }' \
  | jq '.choices[0].message.content'
```

**Expected output:** `"OK"` (or similar short response)

✅ **Success Criteria:**
- [ ] OpenAI API key created
- [ ] Usage limits configured ($50/day recommended)
- [ ] Test completion successful
- [ ] API key saved securely

### 3.4: Store Secrets in AWS Secrets Manager (or Alternative)

**Option A: AWS Secrets Manager (Recommended for Cloud)**

```bash
# Install AWS CLI
# macOS: brew install awscli
# Linux: pip install awscli
# Windows: choco install awscli

# Configure AWS credentials
aws configure

# Create secrets
aws secretsmanager create-secret \
  --name crm-phase3/staging/gmail-oauth \
  --secret-string "{\"client_id\":\"YOUR_CLIENT_ID\",\"client_secret\":\"YOUR_CLIENT_SECRET\",\"refresh_token\":\"YOUR_REFRESH_TOKEN\"}"

aws secretsmanager create-secret \
  --name crm-phase3/staging/twilio \
  --secret-string "{\"account_sid\":\"YOUR_ACCOUNT_SID\",\"auth_token\":\"YOUR_AUTH_TOKEN\",\"whatsapp_number\":\"whatsapp:+14155238886\"}"

aws secretsmanager create-secret \
  --name crm-phase3/staging/openai \
  --secret-string "{\"api_key\":\"YOUR_OPENAI_API_KEY\"}"

# Verify
aws secretsmanager list-secrets --query 'SecretList[?contains(Name, `crm-phase3`)].Name'
```

**Option B: Kubernetes Secrets (For Local Testing Only)**

⚠️ **WARNING:** This stores secrets in base64 (NOT encrypted). Only use for local testing.

```bash
# Create namespace first
kubectl create namespace crm-staging

# Create Gmail secret
kubectl create secret generic gmail-oauth \
  --from-literal=client_id="YOUR_CLIENT_ID" \
  --from-literal=client_secret="YOUR_CLIENT_SECRET" \
  --from-literal=refresh_token="YOUR_REFRESH_TOKEN" \
  -n crm-staging

# Create Twilio secret
kubectl create secret generic twilio \
  --from-literal=account_sid="YOUR_ACCOUNT_SID" \
  --from-literal=auth_token="YOUR_AUTH_TOKEN" \
  --from-literal=whatsapp_number="whatsapp:+14155238886" \
  -n crm-staging

# Create OpenAI secret
kubectl create secret generic openai \
  --from-literal=api_key="YOUR_OPENAI_API_KEY" \
  -n crm-staging

# Verify
kubectl get secrets -n crm-staging
```

✅ **Success Criteria:**
- [ ] All three secrets created (gmail-oauth, twilio, openai)
- [ ] Secrets accessible from cluster
- [ ] Secret names match ExternalSecret manifests

### Common Errors & Fixes

**Error:** `gcloud: command not found`  
**Fix:** Install Google Cloud SDK from prerequisites section.

**Error:** Gmail OAuth flow fails with "redirect_uri_mismatch"  
**Fix:** Ensure redirect URI in OAuth client matches exactly: `http://localhost:8080/oauth2callback`

**Error:** Twilio test message fails with 401 Unauthorized  
**Fix:** Verify Account SID and Auth Token are correct. Check for extra spaces.

**Error:** OpenAI API returns 429 (rate limit)  
**Fix:** Wait 60 seconds and retry. Check usage limits in OpenAI dashboard.

**Error:** AWS Secrets Manager access denied  
**Fix:** Ensure IAM user has `secretsmanager:CreateSecret` permission.

---

## Part 1 Complete ✅

You have now:
- ✅ Installed all required tools
- ✅ Created a local Kubernetes cluster with kind
- ✅ Installed core dependencies (Ingress, cert-manager, External Secrets)
- ✅ Configured external accounts (Gmail, Twilio, OpenAI)
- ✅ Stored secrets securely

**Next Steps (Part 2):**
- Deploy PostgreSQL and Kafka
- Apply Phase 3 application manifests
- Run database migrations
- Deploy observability stack
- Perform smoke tests
- Prepare for 24-hour chaos gate

---

## 4. Deploy PostgreSQL and Kafka

Before deploying the Phase 3 application, you need the data layer (PostgreSQL) and message broker (Kafka).

### Step 4.1: Deploy PostgreSQL

```bash
# Add Bitnami Helm repo
helm repo add bitnami https://charts.bitnami.com/bitnami
helm repo update

# Create namespace if not exists
kubectl create namespace crm-staging --dry-run=client -o yaml | kubectl apply -f -

# Deploy PostgreSQL with persistent storage
helm install postgres bitnami/postgresql \
  --namespace crm-staging \
  --set auth.username=crm_user \
  --set auth.password=crm_password_staging \
  --set auth.database=crm_db \
  --set primary.persistence.size=10Gi \
  --set primary.resources.requests.memory=512Mi \
  --set primary.resources.requests.cpu=250m \
  --wait

# Verify PostgreSQL is running
kubectl get pods -n crm-staging -l app.kubernetes.io/name=postgresql

# Test connection
kubectl run psql-test --rm -it --restart=Never \
  --namespace crm-staging \
  --image=postgres:15 \
  --env="PGPASSWORD=crm_password_staging" \
  -- psql -h postgres-postgresql.crm-staging.svc.cluster.local -U crm_user -d crm_db -c '\l'
```

**Expected output:** List of databases including `crm_db`

✅ **Success Criteria:**
- [ ] PostgreSQL pod running and ready
- [ ] Database `crm_db` accessible
- [ ] Connection test successful

### Step 4.2: Deploy Kafka

```bash
# Deploy Kafka using Strimzi operator (recommended) or Bitnami chart
# Option A: Bitnami Kafka (simpler for local testing)

helm install kafka bitnami/kafka \
  --namespace crm-staging \
  --set replicaCount=3 \
  --set persistence.size=8Gi \
  --set zookeeper.persistence.size=4Gi \
  --set resources.requests.memory=512Mi \
  --set resources.requests.cpu=250m \
  --wait

# Verify Kafka is running
kubectl get pods -n crm-staging -l app.kubernetes.io/name=kafka

# Create required topics
kubectl run kafka-client --rm -it --restart=Never \
  --namespace crm-staging \
  --image=bitnami/kafka:3.6 \
  -- kafka-topics.sh \
    --bootstrap-server kafka.crm-staging.svc.cluster.local:9092 \
    --create --if-not-exists \
    --topic inbound.webform \
    --partitions 3 \
    --replication-factor 2

kubectl run kafka-client --rm -it --restart=Never \
  --namespace crm-staging \
  --image=bitnami/kafka:3.6 \
  -- kafka-topics.sh \
    --bootstrap-server kafka.crm-staging.svc.cluster.local:9092 \
    --create --if-not-exists \
    --topic inbound.gmail \
    --partitions 3 \
    --replication-factor 2

kubectl run kafka-client --rm -it --restart=Never \
  --namespace crm-staging \
  --image=bitnami/kafka:3.6 \
  -- kafka-topics.sh \
    --bootstrap-server kafka.crm-staging.svc.cluster.local:9092 \
    --create --if-not-exists \
    --topic inbound.whatsapp \
    --partitions 3 \
    --replication-factor 2

kubectl run kafka-client --rm -it --restart=Never \
  --namespace crm-staging \
  --image=bitnami/kafka:3.6 \
  -- kafka-topics.sh \
    --bootstrap-server kafka.crm-staging.svc.cluster.local:9092 \
    --create --if-not-exists \
    --topic dlq.processing-failures \
    --partitions 3 \
    --replication-factor 2

# List topics to verify
kubectl run kafka-client --rm -it --restart=Never \
  --namespace crm-staging \
  --image=bitnami/kafka:3.6 \
  -- kafka-topics.sh \
    --bootstrap-server kafka.crm-staging.svc.cluster.local:9092 \
    --list
```

**Expected output:** All four topics listed (inbound.webform, inbound.gmail, inbound.whatsapp, dlq.processing-failures)

✅ **Success Criteria:**
- [ ] 3 Kafka broker pods running
- [ ] All 4 topics created with 3 partitions each
- [ ] Topics list command succeeds

### Common Errors & Fixes

**Error:** `Error: INSTALLATION FAILED: Kubernetes cluster unreachable`  
**Fix:** Verify kubectl context: `kubectl config current-context`

**Error:** PostgreSQL pod stuck in `Pending` state  
**Fix:** Check PVC status: `kubectl get pvc -n crm-staging`. For kind, ensure storage provisioner is available.

**Error:** Kafka topics creation fails with "Connection refused"  
**Fix:** Wait 60 seconds for Kafka to fully start, then retry topic creation.

---

## 5. Run Database Migrations

Apply the Phase 3 schema and migrations to initialize the database.

### Step 5.1: Apply Base Schema

```bash
# Get PostgreSQL pod name
POSTGRES_POD=$(kubectl get pod -n crm-staging -l app.kubernetes.io/name=postgresql -o jsonpath='{.items[0].metadata.name}')

# Copy schema file to pod
kubectl cp database/schema.sql crm-staging/$POSTGRES_POD:/tmp/schema.sql

# Apply base schema
kubectl exec -n crm-staging $POSTGRES_POD -- \
  psql -U crm_user -d crm_db -f /tmp/schema.sql

# Verify tables created
kubectl exec -n crm-staging $POSTGRES_POD -- \
  psql -U crm_user -d crm_db -c '\dt'
```

**Expected output:** Tables listed: `customers`, `tickets`, `interactions`, `customer_memory`

### Step 5.2: Apply Phase 3 Migrations

```bash
# Apply migrations in order (002-007)
for migration in database/migrations/*up.sql; do
  echo "Applying $migration..."
  kubectl cp "$migration" crm-staging/$POSTGRES_POD:/tmp/migration.sql
  kubectl exec -n crm-staging $POSTGRES_POD -- \
    psql -U crm_user -d crm_db -f /tmp/migration.sql
done

# Verify all Phase 3 tables exist
kubectl exec -n crm-staging $POSTGRES_POD -- \
  psql -U crm_user -d crm_db -c '\dt' | grep -E 'processed_messages|gmail_checkpoints|secret_rotation_log|pii_access_log|customer_identity_resolution'
```

**Expected output:** All Phase 3 tables listed:
- `processed_messages` (deduplication)
- `gmail_checkpoints` (Gmail watch state)
- `secret_rotation_log` (secret rotation audit)
- `pii_access_log` (PII access audit)
- `customer_identity_resolution` (identity merging)

✅ **Success Criteria:**
- [ ] Base schema applied (4 core tables)
- [ ] All 6 Phase 3 migration tables created
- [ ] No SQL errors in migration output

### Common Errors & Fixes

**Error:** `relation "customers" already exists`  
**Fix:** Schema already applied. Skip to migrations or drop database and restart: `kubectl exec -n crm-staging $POSTGRES_POD -- psql -U crm_user -d postgres -c 'DROP DATABASE crm_db; CREATE DATABASE crm_db;'`

**Error:** Migration fails with "column already exists"  
**Fix:** Check which migrations were already applied: `kubectl exec -n crm-staging $POSTGRES_POD -- psql -U crm_user -d crm_db -c '\dt'`. Apply only missing migrations.

---

## 6. Deploy Phase 3 Application

Apply the Kustomize manifests to deploy all Phase 3 services.

### Step 6.1: Build and Load Docker Images (Local Only)

For local kind clusters, you need to build and load images into the cluster.

```bash
# Build all service images
docker build -t crm-phase3/api:staging-latest -f services/api/Dockerfile services/api
docker build -t crm-phase3/agents:staging-latest -f services/agents/Dockerfile services/agents
docker build -t crm-phase3/kafka-consumer:staging-latest -f services/kafka-consumer/Dockerfile services/kafka-consumer
docker build -t crm-phase3/gmail-integration:staging-latest -f services/gmail-integration/Dockerfile services/gmail-integration
docker build -t crm-phase3/whatsapp-integration:staging-latest -f services/whatsapp-integration/Dockerfile services/whatsapp-integration

# Load images into kind cluster
kind load docker-image crm-phase3/api:staging-latest --name crm-staging-local
kind load docker-image crm-phase3/agents:staging-latest --name crm-staging-local
kind load docker-image crm-phase3/kafka-consumer:staging-latest --name crm-staging-local
kind load docker-image crm-phase3/gmail-integration:staging-latest --name crm-staging-local
kind load docker-image crm-phase3/whatsapp-integration:staging-latest --name crm-staging-local

# Verify images loaded
docker exec -it crm-staging-local-control-plane crictl images | grep crm-phase3
```

✅ **Success Criteria:**
- [ ] All 5 images built successfully
- [ ] All images loaded into kind cluster
- [ ] Images visible in `crictl images` output

### Step 6.2: Update ConfigMaps with Database/Kafka Endpoints

```bash
# Create ConfigMap for database connection
kubectl create configmap db-config \
  --from-literal=DATABASE_HOST=postgres-postgresql.crm-staging.svc.cluster.local \
  --from-literal=DATABASE_PORT=5432 \
  --from-literal=DATABASE_NAME=crm_db \
  --from-literal=DATABASE_USER=crm_user \
  -n crm-staging \
  --dry-run=client -o yaml | kubectl apply -f -

# Create ConfigMap for Kafka connection
kubectl create configmap kafka-config \
  --from-literal=KAFKA_BOOTSTRAP_SERVERS=kafka.crm-staging.svc.cluster.local:9092 \
  -n crm-staging \
  --dry-run=client -o yaml | kubectl apply -f -

# Create database password secret
kubectl create secret generic db-password \
  --from-literal=DATABASE_PASSWORD=crm_password_staging \
  -n crm-staging \
  --dry-run=client -o yaml | kubectl apply -f -
```

### Step 6.3: Apply Kustomize Manifests

```bash
# Dry-run first to preview resources
kubectl kustomize deployments/k8s/overlays/staging

# Apply staging overlay
kubectl apply -k deployments/k8s/overlays/staging

# Watch deployment progress
kubectl get pods -n crm-staging -w
```

**Expected output:** All pods should reach `Running` state within 2-3 minutes.

### Step 6.4: Verify All Services

```bash
# Check all deployments
kubectl get deployments -n crm-staging

# Check all pods
kubectl get pods -n crm-staging

# Check services
kubectl get svc -n crm-staging

# Check ingress
kubectl get ingress -n crm-staging
```

**Expected output:**
- 5+ deployments (api, agents, kafka-consumer, gmail-integration, whatsapp-integration)
- All pods in `Running` state with `READY 1/1`
- Services exposing each deployment
- Ingress configured (if applicable)

✅ **Success Criteria:**
- [ ] All deployments show `READY` replicas
- [ ] All pods in `Running` state
- [ ] No `CrashLoopBackOff` or `Error` states
- [ ] Services created for each deployment

### Step 6.5: Test Health Endpoints

```bash
# Port-forward API service
kubectl port-forward -n crm-staging svc/api 8000:8000 &

# Test health endpoint
curl http://localhost:8000/healthz

# Expected: {"status": "healthy"}

# Test readiness
curl http://localhost:8000/readyz

# Stop port-forward
pkill -f "port-forward.*svc/api"
```

✅ **Success Criteria:**
- [ ] `/healthz` returns 200 with `{"status": "healthy"}`
- [ ] `/readyz` returns 200

### Common Errors & Fixes

**Error:** Pod stuck in `ImagePullBackOff`  
**Fix:** For kind, ensure images are loaded: `kind load docker-image <image>:<tag> --name crm-staging-local`

**Error:** Pod stuck in `CrashLoopBackOff`  
**Fix:** Check logs: `kubectl logs -n crm-staging <pod-name>`. Common issues: missing env vars, database connection failure.

**Error:** Database connection refused  
**Fix:** Verify PostgreSQL service name: `kubectl get svc -n crm-staging | grep postgres`. Update `DATABASE_HOST` in ConfigMap.

**Error:** Kafka connection timeout  
**Fix:** Verify Kafka service: `kubectl get svc -n crm-staging | grep kafka`. Ensure `KAFKA_BOOTSTRAP_SERVERS` is correct.

---

## 7. Deploy Observability Stack

Install Prometheus, Grafana, Loki, and Tempo for monitoring, logging, and tracing.

### Step 7.1: Install Prometheus Stack

```bash
# Add Prometheus community Helm repo
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update

# Install kube-prometheus-stack (Prometheus + Grafana + Alertmanager)
helm install prometheus prometheus-community/kube-prometheus-stack \
  --namespace observability \
  --create-namespace \
  --set prometheus.prometheusSpec.serviceMonitorSelectorNilUsesHelmValues=false \
  --set grafana.adminPassword=admin \
  --wait

# Verify installation
kubectl get pods -n observability
```

### Step 7.2: Install Loki (Logging)

```bash
# Add Grafana Helm repo
helm repo add grafana https://grafana.github.io/helm-charts
helm repo update

# Install Loki
helm install loki grafana/loki-stack \
  --namespace observability \
  --set promtail.enabled=true \
  --set loki.persistence.enabled=true \
  --set loki.persistence.size=10Gi \
  --wait

# Verify
kubectl get pods -n observability -l app=loki
```

### Step 7.3: Install Tempo (Tracing)

```bash
# Install Tempo
helm install tempo grafana/tempo \
  --namespace observability \
  --set tempo.persistence.enabled=true \
  --set tempo.persistence.size=10Gi \
  --wait

# Verify
kubectl get pods -n observability -l app.kubernetes.io/name=tempo
```

### Step 7.4: Apply ServiceMonitors

```bash
# Apply custom ServiceMonitors for Phase 3 services
kubectl apply -f observability/prometheus/servicemonitors/ -n crm-staging

# Verify ServiceMonitors created
kubectl get servicemonitors -n crm-staging
```

### Step 7.5: Access Grafana Dashboard

```bash
# Port-forward Grafana
kubectl port-forward -n observability svc/prometheus-grafana 3000:80 &

# Open browser to http://localhost:3000
# Login: admin / admin

# Add Loki datasource (if not auto-configured):
# URL: http://loki.observability.svc.cluster.local:3100

# Add Tempo datasource:
# URL: http://tempo.observability.svc.cluster.local:3100
```

✅ **Success Criteria:**
- [ ] Prometheus, Grafana, Loki, Tempo pods running
- [ ] Grafana accessible at localhost:3000
- [ ] ServiceMonitors detecting Phase 3 services
- [ ] Metrics visible in Grafana

### Common Errors & Fixes

**Error:** Prometheus pod stuck in `Pending` (PVC issue)  
**Fix:** Check storage class: `kubectl get storageclass`. For kind, use `--set prometheus.prometheusSpec.storageSpec=null` to disable persistence.

**Error:** Grafana shows "No data" for metrics  
**Fix:** Wait 60 seconds for Prometheus to scrape. Verify ServiceMonitors: `kubectl get servicemonitors -n crm-staging`

---

## 8. Smoke Testing & Basic Validation

Run basic tests to ensure the system is functioning correctly.

### Step 8.1: Test Web Form Submission

```bash
# Port-forward API service
kubectl port-forward -n crm-staging svc/api 8000:8000 &

# Submit test form
curl -X POST http://localhost:8000/api/webform \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Test User",
    "email": "test@example.com",
    "message": "Phase 3 smoke test"
  }'

# Expected: {"ticket_id": "<uuid>", "status": "submitted"}

# Verify ticket created in database
POSTGRES_POD=$(kubectl get pod -n crm-staging -l app.kubernetes.io/name=postgresql -o jsonpath='{.items[0].metadata.name}')
kubectl exec -n crm-staging $POSTGRES_POD -- \
  psql -U crm_user -d crm_db -c "SELECT ticket_number, channel, status FROM tickets ORDER BY created_at DESC LIMIT 1;"
```

✅ **Success Criteria:**
- [ ] Form submission returns 200 with ticket_id
- [ ] Ticket visible in database with `channel='webform'`

### Step 8.2: Test Kafka Message Flow

```bash
# Produce test message to Kafka
kubectl run kafka-producer --rm -it --restart=Never \
  --namespace crm-staging \
  --image=bitnami/kafka:3.6 \
  -- kafka-console-producer.sh \
    --bootstrap-server kafka.crm-staging.svc.cluster.local:9092 \
    --topic inbound.webform \
    --property "parse.key=true" \
    --property "key.separator=:"

# Type this message (then Ctrl+D):
# test-key:{"customer_email":"test@example.com","message":"Kafka test"}

# Check consumer logs
kubectl logs -n crm-staging -l app.kubernetes.io/name=kafka-consumer --tail=50
```

**Expected:** Consumer logs show message processed

✅ **Success Criteria:**
- [ ] Message produced to Kafka successfully
- [ ] Consumer logs show message received and processed
- [ ] No errors in consumer logs

### Step 8.3: Test Gmail Integration (Manual)

```bash
# Send test email to configured Gmail address
# Subject: "Phase 3 Smoke Test"
# Body: "Testing Gmail integration"

# Check gmail-integration logs
kubectl logs -n crm-staging -l app.kubernetes.io/name=gmail-integration --tail=50 -f

# Wait for Pub/Sub push notification (may take 30-60 seconds)
```

**Expected:** Logs show email received, ticket created, response sent

✅ **Success Criteria:**
- [ ] Email triggers Pub/Sub notification
- [ ] Ticket created with `channel='email'`
- [ ] Automated response sent back

### Step 8.4: Test WhatsApp Integration (Manual)

```bash
# Send WhatsApp message to Twilio sandbox number
# Message: "Phase 3 test"

# Check whatsapp-integration logs
kubectl logs -n crm-staging -l app.kubernetes.io/name=whatsapp-integration --tail=50 -f
```

**Expected:** Logs show webhook received, ticket created, response sent

✅ **Success Criteria:**
- [ ] WhatsApp message triggers webhook
- [ ] Ticket created with `channel='whatsapp'`
- [ ] Response received on WhatsApp

---

## 9. Preparing for 24-Hour Chaos Gate

Final preparations before running the 24-hour validation.

### Step 9.1: Verify All Health Checks

```bash
# Run comprehensive health check script
cat > health-check.sh <<'EOF'
#!/bin/bash
echo "=== Phase 3 Health Check ==="

echo "1. Checking all pods..."
kubectl get pods -n crm-staging | grep -v Running && echo "❌ Some pods not running" || echo "✅ All pods running"

echo "2. Checking database..."
POSTGRES_POD=$(kubectl get pod -n crm-staging -l app.kubernetes.io/name=postgresql -o jsonpath='{.items[0].metadata.name}')
kubectl exec -n crm-staging $POSTGRES_POD -- psql -U crm_user -d crm_db -c '\dt' > /dev/null && echo "✅ Database accessible" || echo "❌ Database error"

echo "3. Checking Kafka topics..."
kubectl run kafka-check --rm -it --restart=Never --namespace crm-staging --image=bitnami/kafka:3.6 -- kafka-topics.sh --bootstrap-server kafka.crm-staging.svc.cluster.local:9092 --list | grep -q "inbound.webform" && echo "✅ Kafka topics exist" || echo "❌ Kafka topics missing"

echo "4. Checking observability..."
kubectl get pods -n observability | grep -v Running && echo "❌ Observability pods not ready" || echo "✅ Observability stack running"

echo "=== Health Check Complete ==="
EOF

chmod +x health-check.sh
./health-check.sh
```

### Step 9.2: Set Up Traffic Generator

```bash
# Create traffic generator deployment
cat > traffic-generator.yaml <<'EOF'
apiVersion: apps/v1
kind: Deployment
metadata:
  name: traffic-generator
  namespace: crm-staging
spec:
  replicas: 1
  selector:
    matchLabels:
      app: traffic-generator
  template:
    metadata:
      labels:
        app: traffic-generator
    spec:
      containers:
      - name: generator
        image: curlimages/curl:8.10.1
        command: ["/bin/sh"]
        args:
          - -c
          - |
            while true; do
              curl -X POST http://api.crm-staging.svc.cluster.local:8000/api/webform \
                -H "Content-Type: application/json" \
                -d "{\"name\":\"Load Test\",\"email\":\"load-$(date +%s)@test.com\",\"message\":\"Automated load test\"}" \
                -w "Status: %{http_code}\n" || echo "Request failed"
              sleep 5
            done
EOF

kubectl apply -f traffic-generator.yaml

# Verify traffic generator running
kubectl logs -n crm-staging -l app=traffic-generator --tail=20
```

### Step 9.3: Configure Monitoring Alerts

```bash
# Port-forward Grafana
kubectl port-forward -n observability svc/prometheus-grafana 3000:80 &

# Open http://localhost:3000
# Import Phase 3 dashboards from observability/grafana/dashboards/
# Set up alerts for:
# - Pod restarts > 3 in 5 minutes
# - API p95 latency > 3 seconds
# - Kafka consumer lag > 1000 messages
# - Database connection pool exhaustion
```

### Step 9.4: Document Baseline Metrics

```bash
# Capture baseline metrics before chaos testing
echo "=== Baseline Metrics ($(date)) ===" > baseline-metrics.txt

echo "Pod resource usage:" >> baseline-metrics.txt
kubectl top pods -n crm-staging >> baseline-metrics.txt

echo "Node resource usage:" >> baseline-metrics.txt
kubectl top nodes >> baseline-metrics.txt

echo "Kafka consumer lag:" >> baseline-metrics.txt
kubectl run kafka-lag --rm -it --restart=Never --namespace crm-staging --image=bitnami/kafka:3.6 -- kafka-consumer-groups.sh --bootstrap-server kafka.crm-staging.svc.cluster.local:9092 --describe --all-groups >> baseline-metrics.txt

cat baseline-metrics.txt
```

---

## 10. Ready for 24-Hour Gate Checklist

Before starting the 24-hour chaos validation, ensure all items are checked:

### Infrastructure
- [ ] Kubernetes cluster running with ≥3 worker nodes
- [ ] All Phase 3 pods in `Running` state
- [ ] PostgreSQL accessible and migrations applied
- [ ] Kafka topics created with correct partitions
- [ ] Observability stack deployed (Prometheus, Grafana, Loki, Tempo)

### External Integrations
- [ ] Gmail OAuth configured and tested
- [ ] Twilio WhatsApp sandbox configured and tested
- [ ] OpenAI API key configured with budget headroom
- [ ] All secrets stored securely (AWS Secrets Manager or K8s secrets)

### Application Health
- [ ] All health endpoints (`/healthz`, `/readyz`) returning 200
- [ ] Web form submission working end-to-end
- [ ] Kafka message flow verified (produce → consume → process)
- [ ] Database queries executing successfully
- [ ] No errors in application logs

### Monitoring & Observability
- [ ] Grafana accessible with Phase 3 dashboards
- [ ] Prometheus scraping all ServiceMonitors
- [ ] Loki collecting logs from all pods
- [ ] Tempo receiving traces
- [ ] Baseline metrics documented

### Chaos Testing Preparation
- [ ] Traffic generator deployed and running
- [ ] Chaos testing scripts available (`scripts/chaos/`)
- [ ] Rollback procedures documented (`docs/runbook.md`)
- [ ] On-call playbook reviewed (`docs/oncall-playbook.md`)
- [ ] Emergency contacts identified

### Documentation
- [ ] Runbook accessible (`docs/runbook.md`)
- [ ] Architecture diagrams available (`docs/architecture/`)
- [ ] ADRs documented (`history/adr/`)
- [ ] Phase 3 DoD reviewed (`docs/phase3-dod.md`)

---

## 11. Emergency Rollback Procedures

If critical issues occur during validation:

### Quick Rollback

```bash
# Stop traffic generator
kubectl scale deployment traffic-generator -n crm-staging --replicas=0

# Scale down all Phase 3 services
kubectl scale deployment --all -n crm-staging --replicas=0

# Verify all pods stopped
kubectl get pods -n crm-staging
```

### Full Teardown

```bash
# Delete all Phase 3 resources
kubectl delete namespace crm-staging

# Delete observability stack (if needed)
kubectl delete namespace observability

# For kind cluster, delete entire cluster
kind delete cluster --name crm-staging-local
```

### Restore from Backup

```bash
# Restore database from backup (if configured)
POSTGRES_POD=$(kubectl get pod -n crm-staging -l app.kubernetes.io/name=postgresql -o jsonpath='{.items[0].metadata.name}')
kubectl cp backup.sql crm-staging/$POSTGRES_POD:/tmp/backup.sql
kubectl exec -n crm-staging $POSTGRES_POD -- psql -U crm_user -d crm_db -f /tmp/backup.sql
```

---

## 12. Next Steps

After completing this guide:

1. **Run Dress Rehearsals (T079-T081)**
   - 1-hour validation run
   - 4-hour validation run
   - 8-hour validation run

2. **Execute 24-Hour Chaos Gate (T082-T085)**
   - Multi-channel load testing
   - Chaos injection (pod kills, network delays, resource limits)
   - Continuous monitoring
   - Generate final scorecard

3. **Review Results**
   - Check all SLOs met (p95 latency, error rates, availability)
   - Review incident logs
   - Document lessons learned
   - Update runbooks based on findings

4. **Prepare for Production**
   - Apply learnings to production deployment
   - Set up production monitoring
   - Configure production secrets
   - Plan production rollout

---

## Appendix: Useful Commands

### Quick Status Check
```bash
kubectl get all -n crm-staging
kubectl get pods -n crm-staging -o wide
kubectl top pods -n crm-staging
```

### Log Viewing
```bash
# All logs from a service
kubectl logs -n crm-staging -l app.kubernetes.io/name=api --tail=100

# Follow logs in real-time
kubectl logs -n crm-staging -l app.kubernetes.io/name=kafka-consumer -f

# Logs from all containers in a pod
kubectl logs -n crm-staging <pod-name> --all-containers=true
```

### Database Queries
```bash
POSTGRES_POD=$(kubectl get pod -n crm-staging -l app.kubernetes.io/name=postgresql -o jsonpath='{.items[0].metadata.name}')

# Count tickets by channel
kubectl exec -n crm-staging $POSTGRES_POD -- psql -U crm_user -d crm_db -c "SELECT channel, COUNT(*) FROM tickets GROUP BY channel;"

# Recent interactions
kubectl exec -n crm-staging $POSTGRES_POD -- psql -U crm_user -d crm_db -c "SELECT * FROM interactions ORDER BY created_at DESC LIMIT 10;"
```

### Kafka Operations
```bash
# List consumer groups
kubectl run kafka-groups --rm -it --restart=Never --namespace crm-staging --image=bitnami/kafka:3.6 -- kafka-consumer-groups.sh --bootstrap-server kafka.crm-staging.svc.cluster.local:9092 --list

# Check consumer lag
kubectl run kafka-lag --rm -it --restart=Never --namespace crm-staging --image=bitnami/kafka:3.6 -- kafka-consumer-groups.sh --bootstrap-server kafka.crm-staging.svc.cluster.local:9092 --describe --group crm-ingest-consumer
```

---

**Guide Complete ✅**

You now have a complete deployment from local development to staging, with observability, testing, and chaos preparation in place. Follow the checklist in Section 10 before starting the 24-hour validation gate.

For questions or issues, refer to:
- `docs/runbook.md` — Operational procedures
- `docs/oncall-playbook.md` — Incident response
- `docs/phase3-dod.md` — Definition of Done validation
