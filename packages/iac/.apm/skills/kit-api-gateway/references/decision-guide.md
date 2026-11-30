# Decide whether and which API gateway to use

Verified as of 2026-10 against the sources listed at the end. Product tiers,
feature matrices, and project status change; re-check them before you commit
to a design and record the check date in the
[review worksheet](../assets/gateway-review.md.template).

## Start with "do we need one at all?"

A gateway is another network hop, another failure domain, another bill, and
another place where policy can drift from code. Add one only when at least one
of these is a real, current need:

| Need | Why a gateway helps | Cheaper alternative when the need is small |
| --- | --- | --- |
| Many external consumers with their own keys, plans, and quotas | Products, subscriptions, per-consumer counters, self-service onboarding | Issue OAuth clients and limit in the service |
| Several services behind one public host and versioned paths | Central routing, version sets, uniform errors | A reverse proxy route table (`kit-edge-networking`) |
| One security baseline across teams (token validation, IP rules, size limits) | Policy at global scope that every API inherits | Shared middleware library in each service |
| A developer portal and published contracts for partners | Generated portal, try-it console, onboarding flow | Static docs from the OpenAPI file (`kit-api-contracts`) |
| Protocol mediation (SOAP to REST, header/claim mapping, legacy auth) | Transformation policies without touching the legacy system | An adapter service |
| Shared spend control for model APIs | Token limits and token metrics per consumer | A model gateway (`kit-llm-gateway`) |

If the honest answer is "one internal service and one client", skip the
gateway: put TLS, body limits, and timeouts at the edge
(`kit-edge-networking`) and authentication, rate limiting, and errors in the
service (`kit-auth`, `kit-fastapi-service`). Revisit when a second consumer
or team appears.

## Split responsibilities by layer

Decide ownership per concern before writing any policy. Duplicating a check in
two layers is fine when it is defense in depth; owning it nowhere is the
failure to avoid.

| Concern | Edge (CDN, WAF, load balancer, reverse proxy) | API gateway | Service |
| --- | --- | --- | --- |
| TLS termination, certificates, HTTP/2, HSTS | Owns | Re-terminates or passes through | Trusts forwarded scheme from known hop |
| WAF rules, bot and volumetric DDoS protection | Owns | No | No |
| Connection and request-rate floods per IP | Owns (coarse) | Optional backstop | No |
| Consumer identity: keys, subscriptions, products | No | Owns | Sees a consumer id header at most |
| Token validation (issuer, audience, expiry, signature) | No | Coarse gate | Owns the authoritative check |
| Object-level authorization ("may user X read order 42") | No | Never | Owns |
| Per-consumer rate limits and quotas | No | Owns | Owns limits tied to business state |
| Request shape validation against the contract | No | Optional coarse gate | Owns |
| Error format (`application/problem+json`) | Pass through | For gateway-generated errors | For application errors |
| Caching of public, cacheable responses | CDN | Optional | Emits `Cache-Control`/`ETag` |
| Retries and circuit breaking toward the service | No | Circuit breaker on backend | Owns retries to its own dependencies |
| Model-specific routing, fallbacks, prompt policy | No | Token limits only | `kit-llm-gateway` |

Concept owners in this toolkit: the edge is `kit-edge-networking`, the HTTP
contract and its compatibility rules are `kit-api-contracts`, token
validation in the service is `kit-auth`, application middleware and in-app
rate limiting are `kit-fastapi-service`, and model gateways are
`kit-llm-gateway`. Refer to those skills instead of re-deciding their rules
here.

## Options

### Azure API Management

A managed gateway, management plane, and developer portal. Choose the tier
from the official feature matrix, not from memory; at the verification date the
matrix lists:

| Tier family | Tiers | Notes from the feature matrix |
| --- | --- | --- |
| Consumption | Consumption | Serverless billing, automatic scale; no `rate-limit-by-key` or `quota-by-key`, no VNet, no developer portal, no self-hosted gateway |
| Classic | Developer, Basic, Standard, Premium | Developer has no SLA and is for non-production; Premium adds multi-region, availability zones, VNet injection, and the self-hosted gateway |
| v2 | Basic v2, Standard v2, Premium v2 | All have an SLA and support workspaces; Standard v2 and Premium v2 reach backends in a VNet and accept private endpoints; Premium v2 adds VNet injection and zones |

Facts that change designs (check them again):

- v2 tiers need management API version `2024-05-01` or later and cannot be
  upgraded in place from classic tiers; a move to v2 is a new instance.
- v2 tiers currently lack multi-region deployment, backup and restore, and the
  self-hosted gateway. Plan disaster recovery as redeploy-from-Git plus a
  second instance, not as restore.
- The self-hosted gateway is a container you run
  that pulls configuration from an instance in the Developer or Premium tier.
  Use it when APIs must be served close to on-premises backends; you then own
  its patching, scale, and certificates.
- Workspaces let separate teams own their APIs, products, and policies inside
  one instance, optionally on a dedicated workspace gateway. They are a
  delegation boundary, not an environment boundary.

### Azure edge and ingress services

These sit in front of or beside API Management; none of them replaces its
consumer features. Edge design (TLS, WAF rules, Front Door, Application
Gateway) belongs to `kit-edge-networking`; decide here only what goes behind
it.

| Service | Use it for | It does not provide |
| --- | --- | --- |
| Azure Front Door Standard/Premium with WAF | Global entry, TLS, caching, WAF and bot rules; Premium reaches API Management or apps over Private Link | Consumer keys, plans, quotas, token validation |
| Application Gateway v2 with WAF | Regional layer-7 load balancing and WAF in a VNet; the usual front for API Management in an internal VNet | Consumer keys, plans, quotas, token validation |
| Container Apps ingress | Per-app HTTPS ingress (external or internal) with revision traffic splitting, IP restrictions, CORS, client certificates, and built-in authentication | Consumer management or one policy baseline across apps |

Common chains: Front Door with WAF, then API Management, then the services;
or Application Gateway with WAF, then API Management in an internal VNet. Lock
each hop to the one in front of it. Avoid two API management layers in series
unless each owns a distinct concern.

## Decision record

Write a short record in the repository before provisioning:

1. The needs from the first table that justify the gateway, with consumers named.
2. The responsibility split per concern (copy the second table and fill it).
3. The chosen product and tier or implementation, the feature-matrix rows that
   decided it, and the verification date.
4. What happens when the gateway is down: fail closed for protected APIs; no
   bypass route that skips authentication.
5. The rebuild plan: contracts and policies in Git, so the gateway can be
   recreated from the repository in another tier, region, or instance.

## Sources

- Azure API Management tier feature comparison:
  <https://learn.microsoft.com/en-us/azure/api-management/api-management-features>
- Azure API Management v2 tiers:
  <https://learn.microsoft.com/en-us/azure/api-management/v2-service-tiers-overview>
- Self-hosted gateway overview:
  <https://learn.microsoft.com/en-us/azure/api-management/self-hosted-gateway-overview>
- Workspaces in API Management:
  <https://learn.microsoft.com/en-us/azure/api-management/workspaces-overview>
- Front Door in front of API Management (rechecked 2026-11):
  <https://learn.microsoft.com/azure/api-management/front-door-api-management>
- API Management in an internal VNet with Application Gateway (rechecked
  2026-11):
  <https://learn.microsoft.com/azure/api-management/api-management-howto-integrate-internal-vnet-appgateway>
- Azure WAF on Front Door (rechecked 2026-11):
  <https://learn.microsoft.com/azure/web-application-firewall/afds/afds-overview>
- Azure WAF on Application Gateway (rechecked 2026-11):
  <https://learn.microsoft.com/azure/web-application-firewall/ag/ag-overview>
- Ingress in Azure Container Apps (rechecked 2026-11):
  <https://learn.microsoft.com/azure/container-apps/ingress-overview>
