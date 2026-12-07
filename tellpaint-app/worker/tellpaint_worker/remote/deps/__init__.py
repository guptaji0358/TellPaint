"""Offline dependency packaging for the remote (Kaggle) GPU kernel.

Host side: lock -> prepare (download wheels, verify) -> verify. Kernel side: ``kernel_setup`` (stdlib only).
Never downloads or bundles model weights; never installs anything globally; never enables internet.
"""
from .core import (DepsError, Manifest, WheelInfo, check_closure, inspect_wheel, load_manifest,  # noqa: F401
                   verify_wheelhouse)
