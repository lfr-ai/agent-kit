# Threshold replay

Copy [the calculator](../assets/calibrate.py.template) to `calibrate.py`.
Use the selected label's value in `probabilities`, not the separate confidence
field, a `score`, or the probability of `review`. Validate the complete
[Decision response](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision)
at the provider boundary. This example uses invented observations:

```python
from calibrate import Trial, measure

rows = [
    Trial(expected="review", choice="agent", probability=0.80),
    Trial(expected="fleet", choice="fleet", probability=0.83),
]
for threshold in (0.80, 0.81, 0.85):
    print(measure(trials=rows, threshold=threshold))
```

At `0.80` both requests run, including one missed review. At `0.81` only
the fleet runs. At `0.85` both stop, including one unnecessary review. An
explicit `review` always stops. These thresholds are not recommended defaults.

| Quantity | Denominator |
| --- | --- |
| Missed review | `required_review` |
| Unnecessary review | `total - required_review` |
| Wrong automation on tasks eligible for automation | `automated - missed_review` |
| Review workload | `(total - automated) / total` |

Report counts and mark a rate undefined for an empty denominator. An empty
sample or invalid label, probability or threshold raises `ValueError`.
Repeat by slice and account for uncertainty: zero misses in a tiny sample
cannot justify unattended operation. A threshold is not a policy engine,
a guarantee of probability calibration or a substitute for end-task evaluation.
