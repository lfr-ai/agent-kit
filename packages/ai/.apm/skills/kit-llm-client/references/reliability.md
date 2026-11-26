# Timeouts, retries, rate limits, and circuit breaking

Model calls are slow, rate limited, and occasionally unavailable. Apply every
call policy in one wrapper around the adapter
([policies.py.template](../assets/policies.py.template)) so the
effective behavior is visible and testable.

## Deadlines

- Give every request a per-attempt timeout (`CompletionRequest.timeout_s`)
  and the wrapper an overall deadline covering all attempts and delays
  (`RetrySettings.total_deadline_s`).
- The wrapper shrinks each attempt's timeout to the remaining deadline, so a
  late retry cannot outlive the caller.
- Derive the overall deadline from the user operation: an interactive request
  might allow 20 to 60 seconds; a background job can allow more but must still
  be bounded.
- Streaming responses need a time-to-first-token timeout and an idle timeout
  between chunks, in addition to the total deadline.

## Retry classification

| Error | Retry? | Why |
| --- | --- | --- |
| Timeout, connection failure, 5xx, overloaded | Yes, bounded | Likely transient |
| Rate limited (429) | Yes, honor Retry-After up to a cap | Provider asked us to wait |
| Circuit open | No, fail fast | Protects the provider and our latency |
| Invalid request, unsupported parameter | No | Same request fails again |
| Context too long | No; shrink input instead | Deterministic |
| Content filtered or refused | No | Retrying is an attempt to bypass a control |
| Authentication or permission | No; alert | Configuration defect |
| Budget exceeded | No | Policy decision |
| Malformed structured output | At most one repair round | See structured output reference |

Retrying a completion re-runs generation and is billed again. Retries are safe
for the application only when the call itself has no side effects; tool calls
the model requests must be executed by your code under their own idempotency
rules.

## Backoff

Use capped exponential backoff with full jitter: the delay before retry `n` is
a uniform random value between zero and `min(max_delay, base * 2^(n-1))`.
Jitter spreads retries from many clients so they do not hit the provider in
synchronized waves. If the provider supplies Retry-After, wait at least that
long; if it asks for longer than the configured maximum, fail instead of
holding resources. Stop when the next delay would cross the overall deadline.

## Rate limits and concurrency

Azure OpenAI and Foundry deployments enforce tokens-per-minute and
requests-per-minute quotas per deployment, model, subscription and region, and
return 429 with `retry-after-ms` and `retry-after` headers when throttling.
Client-side controls:

- A concurrency limit per deployment alias (`max_concurrency`) bounds
  in-flight requests and memory.
- For predictable throughput, add a token-bucket limiter keyed by tokens per
  minute, using the estimated input plus maximum output tokens per request.
- Share limits across workers through the gateway or a shared store; a
  per-process limiter alone multiplies with the number of processes.
- Reduce demand before adding capacity: smaller prompts, lower output caps,
  caching of deterministic results, and the Azure Batch API for offline work.

## Circuit breaker

After a threshold of consecutive transient failures, the breaker opens and
calls fail immediately with `LLMCircuitOpenError` for a cool-down period, then
one probe call is allowed. This keeps a provider outage from turning into
thread or connection exhaustion, and gives callers a fast, typed signal to show
a degraded experience. Share one breaker per Azure endpoint across callers.
An abandoned or transiently failed probe reopens for another cool-down;
a permanent error closes the breaker because the provider responded. Earlier
in-flight calls cannot change a newer breaker generation. This is an in-process
guarantee, not a distributed circuit breaker.

## Cancellation

When the user cancels or disconnects, cancel the in-flight task. The wrapper
releases the concurrency slot and reopens an abandoned half-open probe.

## Testing the policies

Inject the clock, sleep and random source. The template tests prove retry
order and delays, Retry-After handling and its cap, deadline shrinking, no
retry across the deadline, permanent errors not retried, budget refusal before
any call, breaker open and probe, the concurrency cap, and content-free logs.

## Sources

- [Azure Architecture Center: transient fault handling (randomized backoff)](https://learn.microsoft.com/azure/architecture/best-practices/transient-faults)
- [Azure Architecture Center: Retry pattern](https://learn.microsoft.com/azure/architecture/patterns/retry)
- [RFC 9110: Retry-After](https://www.rfc-editor.org/rfc/rfc9110#field.retry-after)
- [Microsoft: Azure OpenAI quotas and limits](https://learn.microsoft.com/azure/foundry/openai/quotas-limits)
- [Microsoft: manage Azure OpenAI quota and 429 throttling](https://learn.microsoft.com/azure/foundry/openai/how-to/quota)
- [Microsoft: troubleshoot Azure OpenAI HTTP errors](https://learn.microsoft.com/azure/foundry/openai/how-to/troubleshoot-errors)
- [Python asyncio synchronization primitives](https://docs.python.org/3/library/asyncio-sync.html)
