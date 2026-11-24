"""Own a local LM Studio vision instance for one campaign invocation."""

from __future__ import annotations

from contextlib import contextmanager
import json
import shutil
from pathlib import Path
import subprocess
import time
from typing import Iterator
import uuid

if __package__:
    from .campaign_model import CampaignModelError, _loopback_endpoint
else:
    from campaign_model import CampaignModelError, _loopback_endpoint

DEFAULT_ENDPOINT = "http://127.0.0.1:1234/v1"
_CACHED = {
    "4b": ("Qwen3.5-4B-4bit", "0e7ffd5c629ef7719d4cbc04069232580bfa9d9c"),
    "2b": ("Qwen3.5-2B-4bit", "674aaa7240b91e8012fcad5d791b7dfe5ba90207"),
}


def _lms(*args: str, timeout: float = 80) -> str:
    executable = shutil.which("lms") or str(Path.home() / ".lmstudio/bin/lms")
    try:
        completed = subprocess.run(
            [executable, *args], check=True, capture_output=True, text=True, timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise CampaignModelError(f"LM Studio {args[0]} failed: {error}") from error
    return completed.stdout


def _inventory(action: str) -> list[dict]:
    try:
        records = json.loads(_lms(action, "--json"))
        if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
            raise ValueError
    except ValueError as error:
        raise CampaignModelError(f"LM Studio {action} returned an invalid inventory") from error
    return records


def _snapshot(home: Path, selection: str) -> tuple[Path, str]:
    if selection != "auto" and selection not in _CACHED:
        raise CampaignModelError("local model selection must be auto, 4b or 2b")
    choices = _CACHED if selection == "auto" else {selection: _CACHED[selection]}
    for size, (name, revision) in choices.items():
        snapshot = (home / ".cache/huggingface/hub"
                    / f"models--mlx-community--{name}/snapshots" / revision)
        try:
            config = json.loads((snapshot / "config.json").read_text(encoding="utf-8"))
            index = json.loads((snapshot / "model.safetensors.index.json").read_text(encoding="utf-8"))
            shards = set(index["weight_map"].values())
            if (config.get("vision_config") and shards
                    and all(Path(shard).name == shard and (snapshot / shard).is_file()
                            for shard in shards)
                    and all((snapshot / name).is_file() for name in (
                        "processor_config.json", "tokenizer.json",
                    ))):
                return snapshot, size
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    raise CampaignModelError(f"no complete cached {selection} campaign vision model is available")


def _models_root(home: Path) -> Path:
    try:
        settings = json.loads((home / ".lmstudio/settings.json").read_text(encoding="utf-8"))
        root = Path(settings["downloadsFolder"]).expanduser().resolve(strict=True)
        mlx = root / "mlx"
        if not mlx.is_dir() or not mlx.resolve().is_relative_to(root):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise CampaignModelError("LM Studio's configured MLX model directory is unavailable") from error
    return mlx


def _loaded(identifier: str) -> bool:
    return any(row.get("identifier") == identifier for row in _inventory("ps"))


def _wait_for(check, seconds=8.0):
    deadline = time.monotonic() + seconds
    while not check():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(0.4, remaining))
    return True


def _remove_owned(folder: Path, links: dict[Path, Path]) -> None:
    if folder.is_symlink():
        raise CampaignModelError(f"LM Studio registration changed; retained {folder}")
    actual = set(folder.iterdir())
    if not actual <= links.keys():
        raise CampaignModelError(f"LM Studio registration changed; retained {folder}")
    for link in actual:
        if not link.is_symlink() or link.readlink() != links[link]:
            raise CampaignModelError(f"LM Studio registration link changed; retained {folder}")
    for link in actual:
        link.unlink()
    folder.rmdir()


@contextmanager
def managed_model(
    selection: str = "auto", *, endpoint: str = "", model: str = "",
) -> Iterator[tuple[str, str]]:
    """Yield the explicit local endpoint/model pair or own a cached MLX load.

    An explicit pair is caller-owned. Automatic mode uses a unique identifier
    and individual symlinks to cached weights, then unloads just that identifier.
    A standard Python exception or interrupt unwinds the context.
    """
    if endpoint or model:
        if not endpoint or not isinstance(model, str) or not model.strip():
            raise CampaignModelError("specify both the local endpoint and model")
        _loopback_endpoint(endpoint)
        yield endpoint, model
        return

    home = Path.home()
    snapshot, size = _snapshot(home, selection)
    identifier = f"oracle-campaign-{size}-{uuid.uuid4().hex[:12]}"
    registration = _models_root(home) / identifier
    # Confirm the existing server and selected MLX runtime. Do not try to
    # install or update a runtime while loading a cached model.
    _inventory("ps")
    runtimes = _lms("runtime", "ls")
    if not any("mlx-llm" in row and "✓" in row and "MLX" in row
               for row in runtimes.splitlines()):
        raise CampaignModelError("LM Studio has no selected cached MLX runtime")
    links = {registration / source.name: source for source in snapshot.iterdir()
             if source.is_file()}
    registration.mkdir()
    loading_started = False
    try:
        for link, source in links.items():
            link.symlink_to(source)
        def indexed():
            return any(row.get("modelKey") == identifier and row.get("vision") is True
                       for row in _inventory("ls"))

        if not _wait_for(indexed):
            raise CampaignModelError("LM Studio did not index the cached vision model")
        loading_started = True
        _lms("load", identifier, "--identifier", identifier, "--context-length", "4096",
             "--parallel", "1", "--ttl", "2700", "--yes")
        if not _wait_for(lambda: _loaded(identifier)):
            raise CampaignModelError("LM Studio did not load the owned vision identifier")
        yield DEFAULT_ENDPOINT, identifier
    finally:
        if loading_started and _loaded(identifier):
            _lms("unload", identifier)
            if not _wait_for(lambda: not _loaded(identifier)):
                raise CampaignModelError(f"LM Studio still has {identifier} loaded")
        _remove_owned(registration, links)


ADVISOR_MODEL = "oracle-tools-7b"


@contextmanager
def managed_advisor(endpoint: str, deadline: float) -> Iterator[str]:
    """Own one short-lived Oracle Tools load on the existing LM Studio server."""
    if _loopback_endpoint(endpoint) != _loopback_endpoint(DEFAULT_ENDPOINT):
        raise CampaignModelError("auto consultation requires the local LM Studio endpoint")
    identifier = f"oracle-consult-7b-{uuid.uuid4().hex[:12]}"
    loading_started = False

    def remaining() -> float:
        seconds = deadline - time.monotonic()
        if seconds < 2.0:
            raise CampaignModelError("insufficient time to load a local advisor")
        return seconds

    try:
        models = json.loads(_lms("ls", "--json", timeout=remaining() - 1.5))
        if not isinstance(models, list) or not any(
                isinstance(row, dict) and row.get("modelKey") == ADVISOR_MODEL
                and row.get("deviceIdentifier") is None for row in models):
            raise CampaignModelError("registered local Oracle Tools 7B is unavailable")
        load_timeout = remaining() - 1.5
        loading_started = True
        _lms("load", ADVISOR_MODEL, "--identifier", identifier,
             "--context-length", "4096", "--parallel", "1", "--ttl", "60", "--yes",
             timeout=load_timeout)
        yield identifier
    finally:
        if loading_started:
            # A timed-out CLI may still have started the server-side load.
            # Only address our own ID; the short TTL bounds any delayed load.
            try:
                _lms("unload", identifier, timeout=1.0)
            except CampaignModelError:
                pass
