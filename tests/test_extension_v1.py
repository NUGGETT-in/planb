"""Execute the actual MV3 worker, session and observer code with Chrome API fakes.

This covers event ordering and auth boundaries, not a claim that Chrome loaded
the unpacked extension. A live MoEngage account remains the manual acceptance test.
"""
import shutil
import subprocess
from pathlib import Path

import pytest


def test_extension_v1_runtime_behaviour():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is required for extension runtime tests")
    root = Path(__file__).resolve().parent.parent
    result = subprocess.run([node, "--test", str(root / "tests/js/extension_v1.cjs")],
                            cwd=root, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
