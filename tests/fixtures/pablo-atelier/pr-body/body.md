# atelier run PR-1

plan sha256: 2f32c8b3d8e82a4bf439bf976136595257f1c1dbcb81b655747d63dabe3d6eb4
goal sha256: 6b99df35495e5c7cca65c8bbdc4e7bbf8f2ce9ec78e4da0c55ef3f63e16583c4
goal coverage: allowed
plan area scope: skills/coding/pablo-atelier, tests/fixtures/pablo-atelier/pr-body
sealed steps: 2
step 1: seam S12 pr-body-contract
  ticket: PR-1
  ticket title: the verified ledger becomes a bounded body
  ticket objective: project a verified ledger into the pull request body behind a white list
step 2: seam S10 single-review
  ticket: PR-2
  ticket title: one review round covers the whole plan
  ticket objective: review the whole plan once and repair it inside the same round

## baseline

base commit: 1111111111111111111111111111111111111111
baseline receipt: 3, outcome: advanced, code: none
baseline guard: passed (baseline)
- baseline/passed: python3 -m pytest tests/atelier/test\_pr\_body.py -q finished with exit 0

## guards

receipt 6: guard attempt passed, outcome advanced, code none
- workspace/passed: branch atelier/workflow at 2222222222222222222222222222222222222222, 1 file(s) against 1111111111111111111111111111111111111111
- path-policy/passed: 1 file(s) inside the ticket scope
- ticket-check/passed: python3 -m pytest tests/atelier/test\_pr\_body.py -q finished with exit 0
receipt 11: review-record review-gate failed, outcome advanced, code none
- block-count/passed: 0 BLOCK item(s)
- high-count/failed: 1 HIGH item(s)
- medium-count/passed: 0 MEDIUM item(s)
- verdict/failed: the review closed NEEDS WORK
- agent-verdicts/passed: gating agents: none
receipt 15: guard attempt passed, outcome advanced, code none
- workspace/passed: branch atelier/workflow at 3333333333333333333333333333333333333333, 2 file(s) against 2222222222222222222222222222222222222222
- path-policy/passed: 2 file(s) inside the ticket scope
- ticket-check/passed:
```
python3 -m pytest tests/atelier/test_pr_body.py -q finished with exit 0
stdout:
ok   atelier pr body T61: the body enumerates every piece of evidence without omitting a guard
ok   atelier pr body T62: the same ledger produces the same body with no network and no environment
stderr:
none
```
receipt 20: review-record review-gate passed, outcome advanced, code none
- block-count/passed: 0 BLOCK item(s)
- high-count/passed: 0 HIGH item(s)
- medium-count/passed: 0 MEDIUM item(s)
- verdict/passed: the review closed PASS
- agent-verdicts/passed: gating agents: none

## objective check

argv: python3 -m pytest tests/atelier/test\_pr\_body.py -q
cwd: .
timeoutMs: 420000
outcome: passed
recorded output:
```
python3 -m pytest tests/atelier/test_pr_body.py -q finished with exit 0
stdout:
ok   atelier pr body T61: the body enumerates every piece of evidence without omitting a guard
ok   atelier pr body T62: the same ledger produces the same body with no network and no environment
stderr:
none
```

## review rounds

rounds sealed: 2
sealed review: round 2
verdict: PASS
gate: clean
head: 3333333333333333333333333333333333333333
objective: 2222222222222222222222222222222222222222..3333333333333333333333333333333333333333
items.json sha256: f27bd0c9e171bc22f1a136b629fc6b2ecf8288c0a1b47712f2c1e3e1bd825d9b
items.json bytes: 755
counts: BLOCK=0, HIGH=0, MEDIUM=0, LOW=1, NIT=2, GAP=0, QUESTION=1, FYI=0

## repairs

repair 1 opened: revision 12
repair 1 started: revision 13
repair 1 recorded: revision 14
repair 1 plan sha256: b1bff62a9e54eaed884f3dd15630ae563238842fafa28197ff31f879d18cc7d8
repair 1 manifest sha256: 8dbd3c8dcdcd78978adf013e0eeeb41f490a6de72b81ba8cabd24d0e06f27c08
repair 1 reports: 68128218dfcde5fe86be70135b7f0334116671d14f2ee15129fc142e23cfe489
repair 1 paths: skills/coding/pablo-atelier/scripts/atelier\_pr\_body.py, tests/atelier/test\_pr\_body.py
direct fix: none (0)

## decisions

decision 1 (operation-decide, revision 8):
  source: response-file
  model: not recorded (response-file)
  pass: 1
  threshold: 0.7
  question C-1: label allow, probabilities allow=0.9 deny=0.05
  requestSha256: b6c623bb33fa00148a5a5b689b2c9e46fa91e0212b2591aec16c23b0e42532aa
  responseSha256: 027800ba078e626b4010f881f577f7d331f4ef7d483a11b6168610517c2303e1
decision 2 (operation-decide, revision 17):
  source: response-file
  model: not recorded (response-file)
  pass: 1
  threshold: 0.7
  question C-2: label allow, probabilities allow=0.85 deny=0.1
  requestSha256: 94fde1a17d46a7f8f01a8affe9d7259ef82671e378bec61a37e2c062b131c0ab
  responseSha256: 52f3d96a9221bff176bbaa8abcfc6bdf522280f6379ce9b753bdcc32116d9e14
decision 3 (operation-decide, revision 23):
  source: response-file
  model: not recorded (response-file)
  pass: 1
  threshold: 0.7
  question P-1: label allow, probabilities allow=0.95 deny=0.03
  requestSha256: fd328a306bc8bb094170d50ce5a77bed19e4a8ad4a276f7893642c1cd780d0d3
  responseSha256: 75050fcd3f632dbae63af658e324cad40251896bfbd67c0ae034735a7413ddbb

## final verification

verification receipt: 21, outcome: advanced, code: none
verification guard: passed (verification)
- path-policy/passed: 2 committed file(s) inside the approved paths
- ticket-check/passed: python3 -m pytest tests/atelier/test\_pr\_body.py -q finished with exit 0

## verdict

verdict: verified
state: verified

## binding

evidenceSha256: e3e8663ec4305d060e66988ad9d94b1e137a387be61da881ba4ebb1c11c7f913
