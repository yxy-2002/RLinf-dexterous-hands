# Copyright 2026 The RLinf Authors.
# SPDX-License-Identifier: Apache-2.0
"""0.1.x API compatibility and bundled pipeline configs; no hardware access."""

import threading
import time
from pathlib import Path

import numpy as np
import pytest
import rlinf_dexhand
from rlinf_dexhand import pipeline
from rlinf_dexhand.glove import GloveExpert, LegacyGloveExpert


@pytest.fixture
def no_reader(monkeypatch):
    """Keep reader threads from starting so nothing touches a serial port."""
    monkeypatch.setattr(threading.Thread, "start", lambda self: None)
    monkeypatch.setattr(threading.Thread, "is_alive", lambda self: False)


def test_version_matches_metadata():
    pyproject = Path(__file__).parents[1] / "pyproject.toml"
    if not pyproject.is_file():
        pytest.skip("Requires the source checkout")
    assert f'version = "{rlinf_dexhand.__version__}"' in pyproject.read_text()


@pytest.mark.parametrize(
    "args,kwargs",
    [
        ((), {}),
        (("/dev/ttyACM0",), {}),
        (
            (),
            dict(
                left_port="/dev/ttyACM0",
                right_port=None,
                frequency=60,
                config_file=None,
            ),
        ),
    ],
)
def test_legacy_signature_returns_legacy_expert(no_reader, args, kwargs):
    with pytest.warns(DeprecationWarning, match="pipeline_config"):
        expert = GloveExpert(*args, **kwargs)
    assert isinstance(expert, LegacyGloveExpert)
    np.testing.assert_array_equal(expert.get_angles(), np.zeros(6))
    expert.close()


def test_legacy_expert_extracts_processed_angles():
    angles = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]
    result = LegacyGloveExpert._extract_angles({"left": {"processed": angles}})
    np.testing.assert_allclose(result, angles)
    assert LegacyGloveExpert._extract_angles({}) is None


@pytest.mark.parametrize("name", pipeline.bundled_configs())
def test_bundled_configs_load(name):
    cfg = pipeline.load_config(f"builtin:{name}")
    for section in ("retargeting", "glove"):
        for key, value in cfg[section].items():
            if key.endswith("_file"):
                assert Path(value).is_file()


def test_bundled_config_names():
    assert {"psiglove_1_ruiyan_left", "psiglove_2_ruiyan_left"} <= set(
        pipeline.bundled_configs()
    )
    assert pipeline.resolve_config_path("builtin:psiglove_1_ruiyan_left.yaml") == (
        pipeline.CONFIG_DIR / "psiglove_1_ruiyan_left.yaml"
    )


@pytest.mark.parametrize("name", ["builtin:", "builtin:missing", "builtin:../x"])
def test_unknown_bundled_config_fails(name):
    with pytest.raises(FileNotFoundError, match="available"):
        pipeline.resolve_config_path(name)


def test_bundled_psiglove_2_config_maps_adc_endpoints():
    from rlinf_dexhand.glove.driver import channel_names
    from rlinf_dexhand.types import GloveSample

    cfg = pipeline.load_config("builtin:psiglove_2_ruiyan_left")
    retargeter = pipeline.make_retargeter(cfg)
    names = channel_names("psiglove_2")
    endpoints = {
        "thumb_rotate": (2878.0, 2545.0),
        "thumb_tip": (996.0, 1983.0),
        "index_back": (3041, 1071),
        "middle_back": (3035, 1024),
        "ring_back": (3039, 970),
        "pinky_back": (3041, 997),
    }

    def target(which):
        adc = [2000] * len(names)
        for name, bounds in endpoints.items():
            adc[names.index(name)] = int(bounds[which])
        retargeter.reset()
        for sequence in range(50):  # let the rate limit and averaging settle
            sample = GloveSample(
                "psiglove_2", "left", names, tuple(adc), sequence, time.time()
            )
            values = retargeter.update(sample).values
        return np.asarray(values)

    assert retargeter.spec.action_dim == 6
    np.testing.assert_allclose(target(0), np.zeros(6), atol=1e-6)
    np.testing.assert_allclose(target(1), np.ones(6), atol=1e-6)
