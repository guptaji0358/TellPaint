# TellPaint verification report

- Profile: `full`
- Branch: `Claude/tellpaint-image-edit-verification-748562` at `5e356a6` (worktree: True)
- Generated: 2026-12-10T22:29:12
- Previous report: yes

| Check | Status | Source | Tests (pass/fail/skip) | Exit | Time (s) |
|---|---|---|---|---|---|
| Generated contract drift (`contract-drift`) | **PASS** | reused (cached PASS) | - | 0 | 0.0 |
| Contract consistency (engine/worker/spec) (`contract-consistency`) | **PASS** | reused (cached PASS) | 6/0/0 of 6 | 0 | 0.0 |
| Worker job protocol compatibility (`worker-protocol`) | **NOT AVAILABLE** | executed | - | - | 0.0 |
| Worker cancellation and controller lifecycle (`worker-lifecycle`) | **PASS** | reused (cached PASS) | 35/0/0 of 35 | 0 | 0.0 |
| Desktop bridge protocol and bridge (`desktop-protocol`) | **NOT AVAILABLE** | executed | - | - | 0.0 |
| Worker unit tests (all) (`worker-unit`) | **PASS** | executed | 555/0/0 of 555 | 0 | 116.34 |
| Desktop tests (all) (`desktop-unit`) | **PASS** | executed | 56/0/0 of 56 | 0 | 11.45 |
| Engine->worker integration (root tests) (`root-integration`) | **PASS** | executed | 36/0/0 of 36 | 0 | 132.44 |

## Summary

- PASS: 6  FAIL: 0  SKIPPED: 0  NOT AVAILABLE: 2
- New failures: 0  Baseline failures: 0  Fixed since previous: 0

### worker-protocol: NOT AVAILABLE

- Reason: missing file(s): worker/tests/test_protocol_compat.py

### desktop-protocol: NOT AVAILABLE

- Reason: missing file(s): desktop/tests/test_protocol_bridge.py

## Commands to rerun

```powershell
python scripts/verify_tellpaint.py --only contract-drift
python scripts/verify_tellpaint.py --only contract-consistency
python scripts/verify_tellpaint.py --only worker-protocol
python scripts/verify_tellpaint.py --only worker-lifecycle
python scripts/verify_tellpaint.py --only desktop-protocol
python scripts/verify_tellpaint.py --only worker-unit
python scripts/verify_tellpaint.py --only desktop-unit
python scripts/verify_tellpaint.py --only root-integration
```
