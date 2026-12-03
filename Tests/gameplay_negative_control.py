"""Keep single-site ROM fault injection tied to the actual verified gameplay cartridge."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
from unittest.mock import patch


@contextmanager
def negative_control(runtime_module, parent: bytes, offset: int, replacement: bytes):
    if not replacement or not 0 <= offset <= len(parent) - len(replacement):
        raise ValueError("Invalid fault-injection range")
    fixture = parent[:offset] + replacement + parent[offset + len(replacement):]
    expected = hashlib.sha256(fixture).hexdigest()
    verify_parent = runtime_module.check_gameplay_sha

    def verify_fixture(actual: str) -> Path:
        if actual != expected:
            raise ValueError("Unexpected ROM in fault-injection test")
        return verify_parent(hashlib.sha256(parent).hexdigest())

    with patch.object(runtime_module, "check_gameplay_sha", verify_fixture):
        yield fixture
