# Provio

> Deploy any cloud infrastructure by submitting a simple YAML — no Terraform knowledge required.

---

## What is Provio?

Provio is an open-source self-service infrastructure platform.

Engineers describe what they want in a simple YAML file and raise a Pull Request. Provio reads that request, maps it to the correct OpenTofu module, injects networking and project details automatically, and provisions the resource on your cloud.

No Terraform knowledge needed. No manual variable wiring. No copy-pasting configurations.

---

## How It Works

```
Developer submits a YAML file via Pull Request
        │
        ▼
Provio engine reads the request
        │
        ├── Looks up project details from project-map.yml
        │     (subscription, resource group, location, cost center)
        │
        ├── Looks up network details from network-map.yml
        │     (vnet, subnet, private endpoint settings)
        │
        └── Looks up module from catalog/module-catalog.json
              (maps kind → OpenTofu module URL)
        │
        ▼
Generates OpenTofu configuration automatically
        │
        ▼
On PR    → runs tofu plan, posts output as PR comment
On Merge → runs tofu apply, provisions the resource
```

---

## The Request YAML

This is all a developer needs to submit:

```yaml
project: payments
env: dev
kind: key_vault
instance: 01
inputs:
  sku: standard
```

That is it. Provio handles the rest.

---

## Supported Clouds

| Cloud | Status |
|-------|--------|
| Azure | ✅ Available |
| AWS   | 🔜 Coming soon |
| GCP   | 🔜 Coming soon |

---

## Supported Resource Kinds

| Kind | Description |
|------|-------------|
| `resource_group` | Azure Resource Group |
| `storage_account` | Azure Storage Account |
| `key_vault` | Azure Key Vault |
| `virtual_network` | Azure Virtual Network |

> More kinds are added regularly. See [catalog/module-catalog.json](catalog/module-catalog.json).

---

## Repository Structure

```
provio/
├── engine/                  ← core Python engine
│   ├── router.py            ← reads YAML, maps to module, generates OpenTofu JSON
│   ├── resolver.py          ← resolves project-map and network-map
│   └── validator.py         ← validates YAML before running
│
├── catalog/
│   └── module-catalog.json  ← maps kind to OpenTofu module URL
│
├── .github/
│   └── workflows/
│       └── provision.yml    ← reusable GitHub Actions workflow
│
├── examples/                ← example tower repo structure
│   ├── project-map.yml
│   ├── network-map.yml
│   └── requests/
│       └── provision/
│           └── example.yml
│
├── docs/
│   └── getting-started.md
│
├── tests/
│   └── test_router.py
│
├── requirements.txt
├── LICENSE
└── README.md
```

---

## Tower Repository Structure

Each team has their own **tower repository**. The tower repo contains:

```
my-team-tower/
├── ops/
│   ├── project-map.yml       ← project → subscription, resource group, location
│   └── network-map.yml       ← project → vnet, subnet, private endpoint details
└── requests/
    └── provision/
        └── payments/
            └── dev/
                └── key-vault.yml   ← the resource request
```

---

## project-map.yml Example

```yaml
payments:
  dev:
    subscription: my-azure-subscription-dev
    resource_group_name: rg-payments-dev
    location: canadacentral
    cost_center: "1234"
    business_unit: "Platform Engineering"
  prod:
    subscription: my-azure-subscription-prod
    resource_group_name: rg-payments-prod
    location: canadacentral
    cost_center: "1234"
    business_unit: "Platform Engineering"
```

---

## network-map.yml Example

```yaml
payments:
  canadacentral:
    dev:
      default:
        subnet_name: snet-dev-private
        vnet_name: vnet-dev-canadacentral
        vnet_resource_group: rg-networking-dev
```

---

## module-catalog.json Example

```json
{
  "key_vault": "git::https://github.com/your-org/terraform-modules.git//key-vault",
  "storage_account": "git::https://github.com/your-org/terraform-modules.git//storage-account",
  "resource_group": "git::https://github.com/your-org/terraform-modules.git//resource-group"
}
```

> You can point to any public or private OpenTofu/Terraform module. Bring your own modules.

---

## Per-Resource State Isolation

Each provisioned resource has its own isolated state file:

```
<tower>/<env>/<kind>/<resource-name>.tfstate
```

Examples:
```
payments-tower/dev/key_vault/kv-payments-dev-01.tfstate
payments-tower/dev/storage_account/st-payments-dev-01.tfstate
```

This ensures:
- No lock contention between resources
- Small blast radius — one resource failing does not affect others
- Clean destroy and import per resource

---

## Getting Started

See [docs/getting-started.md](docs/getting-started.md) for full setup instructions.

### Quick Start

**1. Set up your tower repo**

Copy the example structure from [examples/](examples/) into your own repository.

**2. Configure your project-map.yml and network-map.yml**

Add your project, subscription, and network details.

**3. Point to your modules in module-catalog.json**

Map each resource kind to an OpenTofu module URL.

**4. Set up GitHub Actions**

Add the reusable workflow from [.github/workflows/provision.yml](.github/workflows/provision.yml) to your tower repo.

**5. Submit your first request**

Create a YAML file under `requests/provision/` and raise a Pull Request.

---

## Required Secrets

Set these in your tower repository under **Settings → Secrets and variables → Actions**:

### Azure Authentication
- `AZURE_CLIENT_ID`
- `AZURE_CLIENT_SECRET`
- `AZURE_TENANT_ID`
- `AZURE_SUBSCRIPTION_ID`

### OpenTofu State Backend
- `TF_STATE_RESOURCE_GROUP`
- `TF_STATE_STORAGE_ACCOUNT`
- `TF_STATE_CONTAINER`

### Module Access (if using private modules)
- `MODULE_TOKEN`

---

## Why Provio?

| Problem | How Provio Solves It |
|---------|---------------------|
| Developers don't know Terraform | They only write a simple YAML |
| Every team reinvents the same pipelines | One reusable platform workflow for all teams |
| Naming and tagging is inconsistent | Auto-injected from project-map and network-map |
| Hard to track what is deployed where | Per-resource state isolation, full audit trail in Git |
| Locked into one cloud module vendor | Bring any module — official, community, or custom |

---

## Contributing

Contributions are welcome.

- Found a bug? Open an issue.
- Want to add a new resource kind? Add it to the catalog and open a PR.
- Want to add AWS or GCP support? See [docs/contributing.md](docs/contributing.md).

---

## License

MIT License — free to use, modify, and distribute.

---

## Roadmap

- [x] Azure support
- [ ] AWS support
- [ ] GCP support
- [ ] CLI tool (`provio plan`, `provio apply`)
- [ ] Drift detection
- [ ] Cost estimation before apply
- [ ] Slack/Teams notifications
