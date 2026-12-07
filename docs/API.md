# Conversational Agent contract (optional)

The dashboard runs without any API: it reads `data/published/` (see `docs/INTEGRATION.md`).
This contract matters only if a conversational Agent is hosted later. Set
`LOGPULSE_ADVISOR_URL` and the Investigation page gains an "Ask the Agent" panel.

## `POST {LOGPULSE_ADVISOR_URL}/advisor/ask`

Request:

```json
{ "dataset": "bgl", "question": "What is the likely cause?", "anomaly_id": "BGL-A00164" }
```

`anomaly_id` and `incident_id` are optional; at most one is sent.

Response:

```json
{
  "answer": "Short plain-language answer.",
  "facts": [{ "text": "Statement backed by log lines.", "event_ids": ["bgl:BGL:16738"] }],
  "hypotheses": [{ "text": "Possible explanation.", "confidence": "low", "event_ids": [] }],
  "recommendations": [{ "action": "What to do", "priority": "High", "rationale": "Why", "event_ids": [] }],
  "uncertainty": "What the Agent could not establish.",
  "placeholder": false
}
```

- Every fact should cite `event_ids` from the published events.
- `confidence` is `low`, `medium` or `high`.
- Set `placeholder: true` for any answer that is not real analysis; the dashboard labels it.
- Errors: any non-2xx status. The dashboard shows the status and the start of the body.
- Timeout: 120 seconds.
