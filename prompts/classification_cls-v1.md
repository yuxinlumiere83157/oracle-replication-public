# Classification prompt — template `cls-v1` (id `cls-fig3a`)

Status: **Implemented** (P4, 2026-11-13). Code: `oracle_cls/prompt.py` (`render`, `TEMPLATE_VERSION = "cls-v1"`).
Source: arXiv 2410.21136 v2, Figure 3a ("Prompt structure for classification tasks") and §3.3.
Template hash (`oracle_cls.prompt.template_sha256()`): `f1b65780ecebb4bc3718803049d6751462c5a188f66ad370dd84a804155878c1`.
Dated note 2026-12-01 (PAID-FORMAT, DD-103, D23): the exported current names (`render`, `TEMPLATE_VERSION`,
`template_sha256()`) are now template `cls-v2` (`prompts/classification_cls-v2.md`); this template keeps its text and hash
under the frozen names `render_v1`, `V1_VERSION = "cls-v1"`, `V1_CONTROL_VERSION` and `template_sha256_v1()`.
Layer 2, the pinned sample manifest and the pair design use these names.

One user message, no system message, slots in Figure 3a order, separated by one blank line, slot names not printed:

```
{cut}                      <- PV3 only ("Complete class under test")
                           
{docstring}                <- PV2 and PV3 ("If applicable, the docstring is prepended")
{mut}

{tp}                       <- test prefix without the oracle assertion

You are a professional who writes Java test methods. Given the previous data, is the following assertion correct? Answer with only one word

{assertion}
```

- Instruction text: verbatim v2 Figure 3a (no final period; v1 §III-B has one).
- PV1 = MUT + TP; PV2 = docstring + MUT + TP; PV3 = CUT + docstring + MUT + TP (§3.3).
- Leading/trailing blank lines of each field are stripped; inner text unchanged.
- Choices not given by the paper (separators, no slot headers, no system message) are listed in `docs/deviations.md` D1.

Any change to this template gets a new version id (`cls-v2`, ...) and a new file here; runs record the version and hash in `run_manifest.json`.
