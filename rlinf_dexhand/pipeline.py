# Copyright 2026 The RLinf Authors.
# SPDX-License-Identifier: Apache-2.0

"""Validated factories and a single-device teleoperation pipeline."""

from collections.abc import Mapping
from pathlib import Path

import yaml

from .glove.driver import PSIGloveDriver

COMBINATIONS = {
    ("psiglove_2", "channel_linear", "ruiyanhand"),
    ("psiglove_1", "channel_linear", "ruiyanhand"),
}


CONFIG_DIR = Path(__file__).parent / "configs"
BUILTIN_PREFIX = "builtin:"


def bundled_configs():
    """Return the names of the example pipeline configs shipped with the package."""
    return sorted(p.stem for p in CONFIG_DIR.glob("*.yaml"))


def resolve_config_path(path):
    """Resolve ``builtin:<name>`` to a bundled config, or return ``path`` as-is."""
    text = str(path)
    if not text.startswith(BUILTIN_PREFIX):
        return Path(path)
    name = text[len(BUILTIN_PREFIX) :].removesuffix(".yaml")
    candidate = CONFIG_DIR / f"{name}.yaml"
    if not name or "/" in name or not candidate.is_file():
        raise FileNotFoundError(
            f"Unknown bundled config {text!r}; available: {bundled_configs()}"
        )
    return candidate


def load_config(path):
    """Load a pipeline, resolving relative ``*_file`` paths against its YAML.

    ``path`` is a YAML file path, ``builtin:<name>`` for a config bundled
    with the package (see :func:`bundled_configs`), or a mapping with the
    ``glove``, ``retargeting`` and ``hand`` sections. A mapping is copied, and
    its relative ``*_file`` paths are resolved against the working directory.
    """
    if isinstance(path, Mapping):
        cfg = {str(key): value for key, value in path.items()}
        base = Path.cwd()
    else:
        path = resolve_config_path(path).resolve()
        cfg = yaml.safe_load(path.read_text())
        base = path.parent
    for section in ("glove", "retargeting", "hand"):
        if section not in cfg:
            raise ValueError(f"Missing {section}")
    for section in ("glove", "retargeting", "hand"):
        cfg[section] = {str(key): value for key, value in cfg[section].items()}
        for key, value in cfg[section].items():
            if key.endswith("_file") and value:
                cfg[section][key] = str((base / value).resolve())
    validate_config(cfg)
    return cfg


def validate_config(cfg):
    combo = (cfg["glove"]["type"], cfg["retargeting"]["type"], cfg["hand"]["type"])
    if combo not in COMBINATIONS:
        raise ValueError(f"Unsupported combination: {combo}")
    side = cfg["glove"]["side"]
    if side not in ("left", "right") or cfg["hand"]["side"] != side:
        raise ValueError("Hand/glove side mismatch")
    for section in ("retargeting", "glove"):
        for key, value in cfg[section].items():
            if key.endswith("_file") and value and not Path(value).is_file():
                raise FileNotFoundError(value)


def make_retargeter(cfg):
    validate_config(cfg)
    args = {k: v for k, v in cfg["retargeting"].items() if k != "type"}
    from .retargeting.channel_linear import ChannelLinear

    return ChannelLinear(cfg["glove"]["side"], glove_type=cfg["glove"]["type"], **args)


class TeleopPipeline:
    def __init__(self, cfg, driver=None):
        self.cfg = cfg
        self.retargeter = make_retargeter(cfg)
        g = cfg["glove"]
        self.driver = driver or PSIGloveDriver(
            g["type"], g["side"], g["port"], g.get("baudrate", 115200)
        )
        self.sample = None
        self.spec = self.retargeter.spec

    def start(self):
        self.driver.start()

    def read(self):
        self.sample = self.driver.read()
        return self.retargeter.update(self.sample)

    def reset(self):
        self.retargeter.reset()

    def close(self):
        self.driver.close()
