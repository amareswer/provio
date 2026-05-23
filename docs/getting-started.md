# Getting Started with Provio

This guide walks you through setting up Provio for your team from scratch.

---

## What You Need Before Starting

- A GitHub organization or personal account
- An Azure, AWS, or GCP cloud account
- A storage account for OpenTofu state files
  - Azure: Storage Account + Blob Container
  - AWS: S3 Bucket + DynamoDB table for locking
  - GCP: GCS Bucket
- OpenTofu modules for the resources you want to provision
  - You can use official cloud provider modules or write your own

---

## Step 1 — Set Up Your Tower Repo

A tower repo is where your team submits infrastructure requests.
Each team gets their own tower repo.

Create a new GitHub repository for your team. For example:
```
payments-team-tower
```

Inside that repo create this structure:

```
payments-team-tower/
├── .github/
│   └── workflows/
│       └── provision.yml
├── ops/
│   ├── project-map.yml
│   └── network-map.yml
├── requests/
│   └── provision/
│       └── .gitkeep
└── infra/
    └── main.tf
```

---

## Step 2 — Configure project-map.yml

Copy the example from [examples/project-map.yml](../examples/project-map.yml)
into your tower repo at `ops/project-map.yml`.

Update it with your real project details:

```yaml
my-project:
  azure:
    dev:
      subscription: my-azure-subscription-dev
      resource_group_name: rg-my-project-dev
      location: canadacentral
      cost_center: "1234"
      business_unit: "My Team"
      tags:
        ProjectCode: "PROJ-001"
        Owner: "my-team"
```

Add one block per project per cloud per environment.

---

## Step 3 — Configure network-map.yml

Copy the example from [examples/network-map.yml](../examples/network-map.yml)
into your tower repo at `ops/network-map.yml`.

Update it with your real network details:

```yaml
my-project:
  azure:
    canadacentral:
      dev:
        default:
          subnet_name: snet-dev-private
          vnet_name: vnet-dev-canadacentral
          vnet_resource_group: rg-networking-dev
```

---

## Step 4 — Configure module-catalog.json

Copy [catalog/module-catalog.json](../catalog/module-catalog.json)
into your tower repo at `.provio/catalog/module-catalog.json`.

Update the module URLs to point to your own modules:

```json
{
  "azure": {
    "key_vault": "git::https://github.com/your-org/tf-modules.git//azure/key-vault",
    "storage_account": "git::https://github.com/your-org/tf-modules.git//azure/storage-account"
  }
}
```

You can use:
- Your own private modules
- Official Azure/AWS/GCP Terraform Registry modules
- Any public community module

---

## Step 5 — Set Up the Tower Workflow

Create `.github/workflows/provision.yml` in your tower repo:

```yaml
name: Tower Provisioning

on:
  push:
    branches: [ main, master ]
    paths:
      - "requests/provision/**/*.yml"
      - "requests/provision/**/*.yaml"
  pull_request:
    paths:
      - "requests/provision/**/*.yml"
      - "requests/provision/**/*.yaml"
  workflow_dispatch:

jobs:
  provision:
    uses: amareswer/provio/.github/workflows/provision.yml@main
    secrets: inherit
    with:
      tower-prefix: "payments-tower"
      platform-ref: "main"
```

Replace `payments-tower` with a short stable name for your tower.

---

## Step 6 — Set Up GitHub Secrets

In your tower repo go to **Settings → Secrets and variables → Actions**
and add these secrets:

### Azure
| Secret | Description |
|--------|-------------|
| `AZURE_CLIENT_ID` | Service principal client ID |
| `AZURE_CLIENT_SECRET` | Service principal client secret |
| `AZURE_TENANT_ID` | Azure tenant ID |
| `AZURE_SUBSCRIPTION_ID` | Default Azure subscription ID |
| `TF_STATE_RESOURCE_GROUP` | Resource group for state storage |
| `TF_STATE_STORAGE_ACCOUNT` | Storage account name for state |
| `TF_STATE_CONTAINER` | Blob container name for state |

### Private Modules (optional)
| Secret | Description |
|--------|-------------|
| `MODULE_TOKEN` | GitHub token for private module access |

---

## Step 7 — Set Up the infra Backend

Create `infra/main.tf` in your tower repo with the OpenTofu backend configuration:

### Azure Backend
```hcl
terraform {
  backend "azurerm" {}
}

provider "azurerm" {
  features {}
}
```

### AWS Backend
```hcl
terraform {
  backend "s3" {}
}

provider "aws" {}
```

### GCP Backend
```hcl
terraform {
  backend "gcs" {}
}

provider "google" {}
```

---

## Step 8 — Submit Your First Request

Create a YAML file under `requests/provision/` and raise a Pull Request.

Example — `requests/provision/my-project/dev/key-vault.yml`:

```yaml
project: my-project
env: dev
cloud: azure
kind: key_vault
instance: 01

inputs:
  sku: standard

metadata:
  ticket: "PLAT-001"
  owner: "your.name@company.com"
  reason: "Key vault for my project secrets"
```

When you raise the PR:
- Provio runs `tofu plan` and posts the output as a PR comment
- A reviewer approves the PR
- On merge — Provio runs `tofu apply` and provisions the resource

---

## Supported Environments

| Value | Description |
|-------|-------------|
| `dev` | Development |
| `qa` | Quality Assurance |
| `uat` | User Acceptance Testing |
| `preprod` | Pre-production |
| `prod` | Production |
| `sandbox` | Sandbox / experimentation |
| `poc` | Proof of Concept |

---

## Supported Clouds

| Value | Description |
|-------|-------------|
| `azure` | Microsoft Azure |
| `aws` | Amazon Web Services |
| `gcp` | Google Cloud Platform |

---

## Troubleshooting

**Router fails with "project not found"**
Make sure the `project` field in your request YAML exactly matches
a project name in `ops/project-map.yml`.

**Router fails with "kind not found"**
Make sure the `kind` in your request YAML exists in
`.provio/catalog/module-catalog.json` under the correct cloud.

**Plan fails with authentication error**
Check that all required secrets are set correctly in your tower repo
under Settings → Secrets and variables → Actions.

**Plan fails with state backend error**
Check that `TF_STATE_RESOURCE_GROUP`, `TF_STATE_STORAGE_ACCOUNT`,
and `TF_STATE_CONTAINER` are set correctly and the storage account exists.

---

## Need Help?

- Open an issue at [github.com/amareswer/provio/issues](https://github.com/amareswer/provio/issues)
- Check existing issues for common problems
- Contributions are welcome — see the README for how to contribute