"""Classification task (RQ1/RQ2) of Konstantinou, Degiovanni & Papadakis, arXiv 2410.21136 v2.

Modules:
  data       read the Zenodo 23347378 input CSVs, apply the §3.4.3 filter, seeded <=1000 sampling
  prompt     Figure 3a prompt rendering for PV1/PV2/PV3 (+ PV0 no-code control) (template version in TEMPLATE_VERSION)
  decode     free-text answer -> correct / incorrect / not decoded (d2 + audit table) (version in DECODER_VERSION)
  task       Inspect AI task + scorer
  aggregate  Eq. 1 / Eq. 2 accuracies, outcome classes and denominators, decode gate H2, audit sheet
  pairs      CC+CA <-> WC+CA (+ CC+WA) pairing and per-repository pair order (P5)
  sampler    stratified, staged (pilot / main / ext1000) disjoint paired design (P5)
  stats      paired estimator, cluster / stratified bootstrap, statement rules (P5)
  settings   fixed per-model generation settings; local-anchor analysis set (P5)
"""
