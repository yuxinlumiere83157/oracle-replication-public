# Classification prompt — template `cls-v2` (id `cls-fig3a`)

Status: **Implemented** (PAID-FORMAT-BUILD, 2026-12-01 07:29 NZDT, clock read; DD-103). Code: `oracle_cls/prompt.py`.
Source: `cls-v1` (arXiv 2410.21136 v2, Figure 3a and §3.3) plus one appended line (docs/deviations.md D23).
Template hash (`oracle_cls.prompt.template_sha256()`): `91a3598ef11a0437cb5563d7e4e3d3c65ff4f6ea009d250f319c2bb2dd5fed93`.

`cls-v2` is the `cls-v1` prompt of the same item and PV, unchanged, followed by one blank line and this line:

```
Answer with exactly one word: Correct or Incorrect. Do not write anything else.
```

- Everything of `cls-v1` holds unchanged: one user message, no system message, Figure 3a slot order, the paper's
  instruction verbatim, the assertion after it.
- PV0 control `cls-v2-pv0` = `cls-v1-pv0` plus the same blank line and line.
- Used by every layer-3 run from 2026-12-01 (all models, one version). Layer 2 keeps `cls-v1`.
- `cls-v1` stays in `prompts/classification_cls-v1.md` and in code (`render_v1`), for layer 2 and for reading old runs.
