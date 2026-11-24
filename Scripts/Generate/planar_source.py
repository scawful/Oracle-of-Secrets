"""Initialize source graphics once and keep subsequent Yaze pixel edits."""

from pathlib import Path


def publish_artwork(path: Path, builtin: bytes, *, check: bool, from_builtin: bool) -> bytes:
    """A reference comparison or replacement is explicit once artwork exists."""
    if path.is_file() and (check or not from_builtin):
        current = path.read_bytes()
        if len(current) != len(builtin):
            raise ValueError(f"{path}: expected {len(builtin)} bytes, found {len(current)}")
        if check and from_builtin and current != builtin:
            raise ValueError(f"{path}: pixels differ from the built-in reference")
        return current
    if check:
        raise FileNotFoundError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(builtin)
    return builtin
