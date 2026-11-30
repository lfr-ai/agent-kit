"""IaC skills and gateway instructions exclude cluster enablement in delivery."""

from pathlib import Path
import re

import pytest

from agent_kit.composition.root import plan_composition

_ROOT = Path(__file__).resolve().parents[3]
_SKILLS = _ROOT / "packages/iac/.apm/skills"
_INSTRUCTIONS = tuple(
    _SKILLS.parent / "instructions" / name
    for name in (
        "kit-api-management.instructions.md",
        "kit-edge-networking.instructions.md",
    )
)
_BACKEND_OPERATIONS = (
    _ROOT / "packages/backend/.apm/skills/kit-fastapi-service/references/operations.md"
)
_EXCLUSION = (
    "Kubernetes/AKS, kubectl, Helm, and cluster GitOps are not currently supported;\n"
    "future support requires a separately reviewed opt-in package."
)
_EXCLUSION_FILES = {
    f"{owner}/SKILL.md"
    for owner in (
        "kit-api-gateway",
        "kit-delivery-pipelines",
        "kit-edge-networking",
        "kit-infra-review",
    )
}
_CLUSTER_TERMS = re.compile(
    r"\b(?:kubernetes|aks|k8s|kubectl|helm|gitops|kustomize|kustomization"
    r"|flux|fluxcd|argo|flagger|cert-manager|ingress-nginx|preStop"
    r"|runAsNonRoot|terminationGracePeriodSeconds|HTTPRoute|GRPCRoute|GatewayClass)\b"
    r"|gateway[ -]api|application gateway for containers|azure-alb"
    r"|alb\.networking\.azure\.io|Microsoft\.ContainerService/managedClusters"
    r"|azurerm_kubernetes_cluster",
    re.IGNORECASE,
)
_MANIFEST_VERSION = re.compile(
    r"""(?m)(?:^\s*(?:-\s*)?|[{,]\s*)["']?apiVersion["']?\s*:"""
)
_MANIFEST_KIND = re.compile(r"""(?m)(?:^\s*(?:-\s*)?|[{,]\s*)["']?kind["']?\s*:""")
_CLUSTER_FILENAMES = {"chart.yaml", "chart.yml", "chart.lock"}
_RETAINED_ASSETS = {
    "kit-api-gateway/assets/bicep/main.bicep.template",
    "kit-api-gateway/assets/terraform/apim.tf.template",
    "kit-api-gateway/assets/policies/api.xml.template",
    "kit-containers/assets/templates/compose.yaml.template",
    "kit-containers/assets/templates/compose.override.yaml.template",
    "kit-delivery-pipelines/assets/workflows/cd-container-apps.yml.template",
    "kit-delivery-pipelines/assets/workflows/cd-app-service-slots.yml.template",
    "kit-edge-networking/assets/nginx.conf.template",
    "kit-edge-networking/assets/envoy.yaml.template",
    "kit-observability/assets/templates/observability-compose.yaml.template",
}


def _source_texts(root: Path) -> dict[str, str]:
    """Read all skill files, including unlinked resources, without bytecode caches."""
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def _instruction_texts() -> dict[str, str]:
    """Read both canonical gateway instructions, including metadata and scopes."""
    return {
        f"instructions/{path.name}": path.read_text(encoding="utf-8")
        for path in _INSTRUCTIONS
    }


def _findings(relative: str, text: str) -> list[str]:
    """Return cluster paths, instructions or manifest shapes in one delivered file."""
    if relative in _EXCLUSION_FILES:
        text = text.replace(_EXCLUSION, "")
    findings = [
        f"{relative}:{number}: {match.group()}"
        for number, line in enumerate(text.splitlines(), start=1)
        for match in _CLUSTER_TERMS.finditer(line)
    ]
    filename = Path(relative).name.removesuffix(".template").lower()
    if _CLUSTER_TERMS.search(relative) or filename in _CLUSTER_FILENAMES:
        findings.append(f"{relative}: cluster asset path")
    if _MANIFEST_VERSION.search(text) and _MANIFEST_KIND.search(text):
        findings.append(f"{relative}: Kubernetes API manifest shape")
    return findings


def test_iac_source_contains_no_cluster_enablement() -> None:
    sources = _source_texts(_SKILLS) | _instruction_texts()
    assert sources.keys() >= _RETAINED_ASSETS
    findings = [
        finding
        for relative, text in sources.items()
        for finding in _findings(relative, text)
    ]
    assert findings == []
    assert (
        _findings(
            _BACKEND_OPERATIONS.name, _BACKEND_OPERATIONS.read_text(encoding="utf-8")
        )
        == []
    )


@pytest.mark.slow
def test_iac_delivery_plan_contains_no_cluster_enablement() -> None:
    """Check actual planned bytes without writing or generating native output."""
    sources = _source_texts(_SKILLS) | _instruction_texts()
    plan = plan_composition(_ROOT, "fullstack", ("iac",), ())
    prefix = ".apm/skills/"
    delivered = {
        item.relative_path.removeprefix(prefix): item.content.decode("utf-8")
        for item in plan.files
        if item.relative_path.startswith(prefix)
        and item.relative_path.removeprefix(prefix).split("/")[0]
        in {path.name for path in _SKILLS.iterdir() if path.is_dir()}
    }
    instruction_paths = {f".apm/instructions/{path.name}" for path in _INSTRUCTIONS}
    delivered.update(
        {
            item.relative_path.removeprefix(".apm/"): item.content.decode("utf-8")
            for item in plan.files
            if item.relative_path in instruction_paths
        }
    )
    assert delivered == sources
    assert [
        finding
        for relative, text in delivered.items()
        for finding in _findings(relative, text)
    ] == []


@pytest.mark.parametrize(
    "text",
    [
        "apiVersion: v1\nkind: Service\nmetadata:\n  name: api\n",
        "apiVersion: apps/v1\nkind: Deployment\n",
        "apiVersion: example.invalid/v1\nkind: CustomResource\n",
        '{"apiVersion": "v1", "kind": "Service", "metadata": {"name": "api"}}',
        "- apiVersion: apps/v1\n  kind: Deployment\n",
        "kubectl apply --dry-run=server -f deployment.yaml",
        "helm upgrade --install app ./chart",
        "az aks get-credentials --name example",
        "Install the ALB Controller for Application Gateway for Containers.",
        "Promote the image through Argo Rollouts or Flux GitOps.",
        "Set terminationGracePeriodSeconds and a preStop hook.",
        "resource cluster 'Microsoft.ContainerService/managedClusters@2026-01-01'",
    ],
)
def test_guard_rejects_cluster_manifests_and_procedures(text: str) -> None:
    assert _findings("kit-edge-networking/assets/nested/example.template", text)


@pytest.mark.parametrize("instruction", _INSTRUCTIONS, ids=lambda path: path.stem)
@pytest.mark.parametrize(
    "text",
    [
        "description: Apply to Application Gateway for Containers.",
        'applyTo: "**/*httproute*.yaml"',
        "- Use Gateway API fields and alb.networking.azure.io policies.",
        "- Run helm install app ./chart.",
    ],
)
def test_guard_rejects_cluster_instruction_metadata_and_bodies(
    instruction: Path, text: str
) -> None:
    assert _findings(f"instructions/{instruction.name}", text)


@pytest.mark.parametrize("instruction", _INSTRUCTIONS, ids=lambda path: path.stem)
def test_guard_preserves_supported_instruction_guidance(instruction: Path) -> None:
    text = (
        "description: Apply to API Management and reverse proxies.\n"
        'applyTo: "**/apim/**,**/nginx/**"\n'
        "- Keep <base /> and Key Vault-backed named values.\n"
        "- Trust forwarded headers only from known proxies; route on readiness.\n"
    )
    assert _findings(f"instructions/{instruction.name}", text) == []


@pytest.mark.parametrize(
    "text",
    [
        "services:\n  api:\n    image: example@sha256:PIN_IMAGE_DIGEST\n",
        "apiVersion: 1\ndatasources:\n  - name: Prometheus\n",
        "Use Azure Container Apps, App Service, and API Management.",
        "Keep /healthz and /readyz with bounded probes and graceful SIGTERM.",
        _EXCLUSION,
    ],
)
def test_guard_preserves_supported_interfaces_and_explicit_exclusion(text: str) -> None:
    assert _findings("kit-edge-networking/SKILL.md", text) == []


def test_exclusion_does_not_hide_appended_commands() -> None:
    assert _findings("kit-edge-networking/SKILL.md", _EXCLUSION + "\nhelm install app")


@pytest.mark.parametrize(
    "relative",
    [
        "kit-api-gateway/assets/k8s/empty.yaml.template",
        "kit-edge-networking/assets/gateway-api/empty.yaml.template",
        "kit-delivery-pipelines/assets/nested/Chart.yaml.template",
        "kit-delivery-pipelines/references/gitops.md",
    ],
)
def test_guard_rejects_cluster_paths_even_without_manifest_content(
    relative: str,
) -> None:
    assert _findings(relative, "")


def test_guard_scans_unlinked_nested_assets(tmp_path: Path) -> None:
    asset = tmp_path / "kit-edge-networking/assets/unlinked/deployment.yaml.template"
    asset.parent.mkdir(parents=True)
    asset.write_text("apiVersion: apps/v1\nkind: Deployment\n", encoding="utf-8")
    sources = _source_texts(tmp_path)
    assert len(sources) == 1
    assert all(_findings(relative, text) for relative, text in sources.items())
