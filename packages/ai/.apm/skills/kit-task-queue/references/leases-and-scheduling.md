# Leases, timeouts, scheduling, and shutdown

## Visibility timeouts and leases

When a worker receives a message, the broker hides it for a visibility timeout
(a lease). If the worker does not acknowledge in time, the message becomes
visible again and another worker processes it.

- The lease must exceed the handler's normal runtime. For long or variable
  work, extend the lease periodically while the handler runs (the template
  worker renews every `renew_every_s`, which must be well below the lease).
- The handler timeout (`HandlerSpec.timeout_s`) must be shorter than what the
  lease can cover, so the worker stops work it can no longer own.
- The template broker rejects a stale acknowledgement (`LeaseLostError`).
  A claim alone cannot prevent a late write or undo a provider call; protect
  [each side effect](delivery-semantics.md#where-deduplication-happens).
- Prefetch or batch size multiplies lease pressure: messages waiting in a
  worker's local buffer age while invisible to others. Keep prefetch low for
  long tasks.

## Timeout hierarchy

| Timeout | Must be | Template |
| --- | --- | --- |
| Downstream call timeout | Shorter than the handler timeout | Set in each adapter |
| Handler timeout | Shorter than lease coverage | `HandlerSpec.timeout_s` |
| Lease (visibility) | Longer than the renewal interval and the normal runtime | `WorkerSettings.visibility_timeout_s` |
| Idempotency lease | Longer than handler timeout, so duplicates wait | `WorkerSettings.idempotency_lease_s` |
| Graceful shutdown window | Longer than the handler timeout, or in-flight work is abandoned | Process manager setting |

## Delayed and scheduled work

- Delays: use the broker's delay or a not-before time; long delays may exceed
  broker limits, so store far-future work in a database and enqueue it when due.
- Periodic jobs: run exactly one scheduler (leader-elected or a managed
  scheduler); multiple schedulers enqueue duplicates. Give each run an
  idempotency key derived from the schedule slot, for example
  `report.daily:2026-01-01`, so duplicates and catch-up runs are harmless.
- Decide catch-up behavior after downtime: run every missed slot, only the
  latest, or none. Write it down per job.
- Express schedules in UTC and test daylight-saving boundaries if business
  schedules use local time.

## Concurrency, priority, and fairness

- Bound worker concurrency by the scarcest dependency (database connections,
  API rate limits), not by CPU count.
- Separate queues for latency-sensitive and bulk work so a backlog of bulk
  tasks cannot starve interactive ones.
- For multi-tenant workloads, cap in-flight tasks per tenant or shard queues
  so one tenant cannot monopolize workers.
- Bound queue depth or producer rate; reject or shed load at enqueue time with
  a clear error instead of building an unbounded backlog.

## Cancellation and shutdown

- On shutdown, stop receiving, let in-flight handlers finish within the
  window, and leave unfinished messages unacknowledged so they reappear (the
  template's `Worker.run` loop stops at the next batch boundary).
- Task cancellation by users is a state change: record it, and have handlers
  check it at safe points; do not rely on killing worker processes.
- Partial side effects must be either idempotent on retry or compensated
  explicitly; document which for each task type.

## Resumable AI jobs

For a long document, summarize one chunk per delivery, then combine saved
summaries in bounded batches. The worker template handles delivery, not job
ownership. Use a durable job store with conditional writes, protected output
storage and a [transactional outbox](delivery-semantics.md#producing-tasks-reliably).

### Run one slice

1. Authorize the caller for the tenant, inputs and operation. Bind the job
   revision to immutable input and prompt references, model and tool versions.
   Changed inputs require a new revision. Create a `queued` job and its first
   `ready` step together with an outbox entry. Send only job id, revision,
   step id and checkpoint sequence in the versioned payload. Derive the
   envelope's idempotency key from those fields, not the delivery attempt.
2. Reload the job on every delivery. Skip stale revisions or sequences,
   completed steps and terminal jobs. Recheck access and pinned versions
   before reading data or calling a tool; never substitute the latest version.
   Atomically claim the expected `ready` step or reclaim an expired `running`
   step. Increment the claim generation and set job and step to `running`.
   Defer to a live owner.
3. Bound the slice by time, calls and tokens. Reserve its cost against the
   job budget before dispatch; retries count against the same deadline and
   budget. Leave time to checkpoint before the handler timeout.
4. Before a provider call, persist its intent, request digest and stable
   operation key, for example `tenant7:job42:r3:chunk4:summarize`. Pass the
   key downstream where supported. Reuse a matching receipt; reject a changed
   request under the same key. Never key an effect by attempt or worker.
5. Validate the result and durably store it under an immutable reference
   before marking the step complete. In one transaction checkpoint the output
   reference, receipt, budget used and next cursor, advance the sequence,
   mark the step `done` and create the next `ready` step and outbox entry.
   On the last step, record the final output and mark the job `succeeded`
   instead. Only after commit mark the envelope key done and acknowledge.

### Stop and resume

For a pause, checkpoint the waiting state on both job and step, advance
the sequence and acknowledge after commit. Schedule no successor and hold
no lease while waiting. Resume through the outbox with a new envelope key
for the new sequence, preserving the provider operation key.

- **Lost ownership:** Check the lease and claim before each effect. Guard
  checkpoints and completion with a compare-and-set on revision, step,
  sequence, `running` state and current, unexpired claim generation. On failed
  renewal or a rejected write, stop. Do not publish late output, schedule
  more work, release another owner's claim or acknowledge a stale receipt.
- **Uncertain provider outcome:** After a timeout or a crash with an unresolved
  intent, look up the operation by key or provider request id. Recover the
  result if committed. Retry only after confirmed non-execution or under a
  provider guarantee that still deduplicates the same key. Otherwise pause
  in `reconciling`: a second call could duplicate the charge or effect.
- **Known failure:** Return the step to `ready` for a
  [bounded retry](retries-and-dead-letter.md#backoff-with-jitter) only for
  safe transient failures. Mark job and step `failed` on permanent failure
  or exhausted limits.
- **Review:** On a review decision, low confidence or missing approval, pause
  in `awaiting_review` before further generation, tools or effects. Save the
  reason and proposed action reference. Record an authorized human decision
  only for that waiting revision, step and sequence. Approval returns the
  step to `ready`; rejection or expiry ends the job without acting. Silence
  never grants approval.
- **Cancellation:** Authorize and persist `cancel_requested` on the job,
  including while paused. Block claims, retries, resumes and success commits.
  Check between calls, request cancellation of in-flight work where supported
  and reconcile any partial effects. Mark unfinished steps and the job
  `cancelled` after bounded cleanup; cancellation does not undo prior effects.

### Change worker versions

- **Roll forward:** Version the envelope and checkpoint separately. Deploy
  workers that can resume old checkpoints before emitting the new format.
  Route incompatible revisions to separate worker pools; retain old workers
  for queued, running and paused jobs until they drain or migrate.
- **Roll back:** Stop new-format writes first. Route only compatible work to
  the previous workers. Keep a compatible worker for newer checkpoints or
  park them for a verified migration. Preserve operation keys, receipts and
  review decisions; never restart a job to bypass an unreadable checkpoint.

## Sources

- [Compare Azure Storage queues and Service Bus queues: leases and locks](https://learn.microsoft.com/azure/service-bus-messaging/service-bus-azure-and-service-bus-queues-compared-contrasted)
- [Azure Service Bus: message locks and settlement](https://learn.microsoft.com/en-us/azure/service-bus-messaging/message-transfers-locks-settlement)
- [RabbitMQ consumer prefetch](https://www.rabbitmq.com/docs/consumer-prefetch)
- [Celery configuration: broker_transport_options and visibility timeout](https://docs.celeryq.dev/en/stable/userguide/configuration.html)
- [Celery periodic tasks](https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html)
