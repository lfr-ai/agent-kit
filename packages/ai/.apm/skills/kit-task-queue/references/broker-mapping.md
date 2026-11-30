# Mapping the contract onto brokers

The neutral `Broker` port in
[task_contracts.py.template](../assets/task_contracts.py.template) names the
operations every adapter must provide. This table maps them onto common
brokers so adapters stay thin and behavior stays consistent.

| Port operation | Azure Service Bus | Azure Storage Queues | RabbitMQ | Redis Streams | Celery |
| --- | --- | --- | --- | --- | --- |
| `enqueue(delay_s)` | Send a scheduled message (ScheduledEnqueueTime) | Put Message with an initial visibility timeout | Publish; delay via a delayed-message plugin or TTL plus dead-letter exchange | XADD; delay needs a sorted set or scheduler | `apply_async(countdown=...)` |
| `receive(visibility)` | Receive in peek-lock mode; the queue's lock duration is the lease | Get Messages with a visibility timeout | Consume with manual acks and prefetch | XREADGROUP into a consumer group (pending entries list) | Worker with `task_acks_late` and prefetch multiplier |
| `ack` | Complete | Delete Message with the pop receipt | basic.ack | XACK | Automatic after task returns (late ack) |
| `retry(delay_s)` | Abandon (redelivers at once), or schedule a delayed copy and complete the original | Update Message visibility to the delay | Nack and republish with delay | Leave pending, reclaim later with XAUTOCLAIM | `autoretry_for` with backoff and jitter |
| `extend(visibility)` | Renew the message lock, or let the SDK renew it automatically | Update Message visibility | Not needed while the channel is open (consumer timeout applies) | Re-claim to reset idle time | Transport lease (Redis visibility timeout, Service Bus lock) must cover runtime |
| `dead_letter(reason)` | Dead-letter with reason and description; automatic after the max delivery count | No automatic dead-lettering; move to a poison queue at a dequeue-count limit | Reject without requeue to a dead-letter exchange | XADD to a dead-letter stream, then XACK | `Reject(requeue=False)` plus broker dead-letter config |
| Delivery count | DeliveryCount property | DequeueCount property | Delivery count header on quorum queues | Delivery counter in XPENDING | `request.retries` (retries only) |

## Notes per broker

- Service Bus peek-lock receives are at least once (receive-and-delete is at
  most once). Locks last the queue's lock duration (at most five minutes) and
  expire unless renewed. After the max delivery count (10 by default) the
  broker moves the message to the queue's dead-letter subqueue. Scheduled
  messages, sessions for FIFO ordering per session key (not on the Basic
  tier), and duplicate detection windows complement but do not replace
  application idempotency.
- Storage Queues are at least once and do not guarantee order. The visibility
  timeout is a per-message lease (30 seconds by default, up to seven days)
  that Update Message extends. There is no automatic dead-lettering or
  duplicate detection: the adapter checks DequeueCount and moves poison
  messages to a separate queue itself.
- RabbitMQ quorum queues track delivery counts and support a delivery limit;
  classic queues need application-side counting.
- Redis Streams keep unacknowledged entries in a pending list; a reaper must
  reclaim entries from dead consumers, and retention trimming must not drop
  pending work.
- Celery acknowledges early by default; set late acknowledgement and
  reject-on-worker-lost for at-least-once delivery, and size the Redis
  transport visibility timeout above the longest task plus countdown.
  [celery_app.py.template](../assets/celery_app.py.template) applies these
  settings for Redis (for example Azure Managed Redis) or RabbitMQ.
- Kombu also ships `azureservicebus` and `azurestoragequeues` transports.
  Celery's broker overview does not list them, and Kombu marks their features
  as unreviewed. The Service Bus transport receives in peek-lock mode, sets
  the lock duration from `peek_lock_seconds` (at most 300) on queues it
  creates, and renews locks only with `use_lock_renewal`. The Storage Queues
  transport deletes each message as it receives it, so late acknowledgement
  does not survive a worker crash. Run the contract tests against the chosen
  transport before relying on it.

## Choosing

Prefer the queue your platform already operates well. Pick by the features
you need (delays, ordering, lock renewal, dead-lettering, delivery counts) and
by operational maturity, then implement the port once and run the same
contract tests against the adapter and the in-memory broker.

## Sources

- [Azure Service Bus message sessions and scheduling](https://learn.microsoft.com/en-us/azure/service-bus-messaging/message-sequencing)
- [Azure Service Bus: message transfers, locks, and settlement](https://learn.microsoft.com/azure/service-bus-messaging/message-transfers-locks-settlement)
- [Azure Service Bus dead-letter queues](https://learn.microsoft.com/azure/service-bus-messaging/service-bus-dead-letter-queues)
- [Compare Azure Storage queues and Service Bus queues](https://learn.microsoft.com/azure/service-bus-messaging/service-bus-azure-and-service-bus-queues-compared-contrasted)
- [RabbitMQ quorum queues](https://www.rabbitmq.com/docs/quorum-queues)
- [Redis Streams](https://redis.io/docs/latest/develop/data-types/streams/)
- [Celery configuration reference](https://docs.celeryq.dev/en/stable/userguide/configuration.html)
- [Kombu Azure Service Bus transport](https://docs.celeryq.dev/projects/kombu/en/stable/reference/kombu.transport.azureservicebus.html)
- [Kombu Azure Storage Queues transport](https://docs.celeryq.dev/projects/kombu/en/stable/reference/kombu.transport.azurestoragequeues.html)
