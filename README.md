# tz-generator

## 166 Tech edition (multi-service)

- `/` landing page, `/chat` AI project consultant, `/admin` admin panel.
- Services and wording come from `data/knowledge.yaml` (copied from https://166tech.az/, edit this file to change them).
- Question flows per service: `data/questions.yaml` (`services:` key; absent = website only). Module/screen suggestions: `data/templates.yaml`.
- Without an LLM key the chat runs on the rule-based fallback and the UI shows a warning. Set e.g. `OPENAI_API_KEY`, see `.env.example`.
- `SHOW_ESTIMATES=1` enables the sample hour/price calculation for websites. Leave it off until `modules.yaml` holds your real rates.
- Tests: `python -m pytest -q` (159 tests, including every service end to end).
