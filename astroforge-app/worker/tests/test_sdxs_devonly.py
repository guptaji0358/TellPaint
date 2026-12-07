"""SDXS ONNX dev-fixture tests.

The scheduler maths test always runs. The end-to-end test runs only when the dev
weights exist locally (never downloaded by tests; never shipped).
"""
import numpy as np
import pytest

from astroforge_worker.backend import OpContext
from astroforge_worker.backends.sdxs_onnx import SdxsOnnxBackend, one_step_prev_sample


def test_one_step_is_finite_and_shape_preserving():
    rng = np.random.default_rng(0)
    x = rng.standard_normal((1, 4, 8, 8))
    e = rng.standard_normal((1, 4, 8, 8))
    out = one_step_prev_sample(x, e)
    assert out.shape == x.shape and np.isfinite(out).all()


def test_dev_backend_is_never_auto_selected():
    from astroforge_worker.registry import Registry
    r = Registry()
    try:
        picked = r.select("image.generate")
    except Exception:
        picked = None
    assert picked is None or picked.kind not in ("dev", "test")


_ok, _why = SdxsOnnxBackend().available()


@pytest.mark.skipif(not _ok, reason=f"dev weights absent: {_why}")
def test_generates_real_nonconstant_image():
    ctx = OpContext(params={"prompt": "a red fox in snow", "width": 256, "height": 256, "seed": 1},
                    progress=lambda *a, **k: None, check_cancel=lambda: None)
    r = SdxsOnnxBackend().run("image.generate", ctx, {})
    img = r.images[0]
    assert img.shape == (256, 256, 3) and img.dtype == np.uint8
    assert img.std() > 20
    assert "not licence-cleared" in r.meta["warning"]
