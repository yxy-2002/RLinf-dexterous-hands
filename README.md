# RLinf-dexterous-hands

Dexterous hand and data-glove drivers for RLinf.

The package reads a PSI data glove, maps the reading to a dexterous hand and
returns named joint targets. It also provides the hand drivers. Episode
management, storage, control policy and visualisation stay with the caller
(for example RLinf's real-world environments).

| Component | Supported |
|---|---|
| Hands | **Ruiyan** five-finger hand (custom serial protocol), **Aoyi** five-finger hand (Modbus RTU) |
| Gloves | **PSI data glove**: `psiglove_1` (21-channel frames) and `psiglove_2` (22-channel frames) |
| Retargeting | `channel_linear`: six normalised Ruiyan positions in `[0, 1]` |

Supported pipeline combinations are `psiglove_1` or `psiglove_2` with
`channel_linear` and `ruiyanhand`. `psiglove_1`/`psiglove_2` name the frame
layouts, not vendor hardware generations. Unsupported combinations, channel
counts or left/right mismatches raise an error; the package never guesses a
device or pads missing values.

## Installation

```bash
pip install "RLinf-dexterous-hands[glove]"   # Ruiyan hand + PSI glove pipeline
pip install "RLinf-dexterous-hands[aoyi]"    # adds pymodbus for the Aoyi hand
pip install "RLinf-dexterous-hands[all]"
```

The package needs only NumPy, PySerial and PyYAML; it does not need ROS or RLinf.

## Glove-to-hand pipeline

Each pipeline config has three sections: `glove`, `retargeting` and `hand`.
Relative `*_file` paths are resolved against the YAML file.

```yaml
schema_version: 1
glove: {type: psiglove_1, side: left, port: /dev/ttyACM0, baudrate: 115200}
retargeting: {type: channel_linear}
hand: {type: ruiyanhand, side: left}
```

Two example configs ship with the package and can be loaded as
`builtin:<name>`:

| Bundled config | Glove | Calibration |
|---|---|---|
| `builtin:psiglove_1_ruiyan_left` | `psiglove_1` | `glove/psi_glove_driver/default_config.yaml` |
| `builtin:psiglove_2_ruiyan_left` | `psiglove_2` | `configs/calibrations/psiglove_2_ruiyan_left_*.yaml` |

Both use `/dev/ttyACM0`; set the glove port, preferably to a stable
`/dev/serial/by-id/` path. The `psiglove_2` endpoints were measured on one
glove. To use your own glove, copy the config and its `calibrations/` files
and re-measure the endpoints.

A `psiglove_2` config uses these retargeting keys:

- `retargeting.mapping_file`: per-channel ADC endpoints under
  `master_hand.<side>_hand_limits.<finger>`, each entry with `name`, `min` and
  `max`.
- `retargeting.calibration_file` (optional): clip ranges in the
  `default_config.yaml` layout.
- `retargeting.source_channels` and `retargeting.inverted_outputs` (optional)
  select which glove signal drives each of the six Ruiyan outputs.

```python
from rlinf_dexhand.pipeline import TeleopPipeline, load_config

config = load_config("builtin:psiglove_1_ruiyan_left")  # or a YAML path
pipeline = TeleopPipeline(config)
try:
    pipeline.start()
    target = pipeline.read()
    print(target.spec.joint_names, target.values)
finally:
    pipeline.close()
```

The data flow is `PSIGloveDriver.read() → GloveSample → ChannelLinear.update()
→ HandTarget`. The caller sets the sampling rate; `reset()` clears the filter
history. `pipeline.sample` holds the raw sample and `pipeline.spec` the joint
order, units and limits. Read errors raise exceptions instead of returning
zeros. Malformed frames raise `GloveFrameError`, a subclass of `ValueError`.

`channel_linear` selects six glove channels, applies a two-stage linear
mapping, limits the per-frame change and averages up to ten frames. The filter
window is counted in frames, so its duration depends on the sampling rate.

## Glove reader with frame-loss fallback

`rlinf_dexhand.glove.GloveExpert` runs the pipeline in a background thread for
teleoperation:

```python
from rlinf_dexhand.glove import GloveExpert

expert = GloveExpert(pipeline_config="/absolute/path/glove.yaml")
try:
    target = expert.get_target()   # waits up to startup_timeout for the first frame
    state = expert.get_state()     # target, connected, generation
finally:
    expert.close()
```

`pipeline_config` also accepts a config mapping, such as one already returned by
`load_config`.

- Read timeouts, truncated frames, bad headers and CRC errors drop the frame
  and keep the last valid target. Bad frames never reach the retargeter.
- If no valid frame arrives within `startup_timeout` seconds (default 3),
  `get_target()` raises instead of returning zeros.
- `get_state()` reports `connected=False` after a serial disconnect or when no
  fresh frame has arrived for 0.5 s. The `generation` counter increases after
  recovery, so callers can re-arm teleoperation. The retargeter's filter state
  is reset before the first frame of each generation, so identical readings
  give identical targets across a reconnect. Safe teleoperation should use
  `get_state()`, not the cached `get_target()`.
- Serial I/O errors close the port and retry once per second. Mapping errors
  and CRC-valid frames with the wrong channel count are fatal.
- Warnings are throttled to one per `warning_interval` seconds (default 5).
  Recovery is logged at INFO.

### 0.1.x compatibility

Calls without `pipeline_config`, such as
`GloveExpert(left_port=..., right_port=..., frequency=..., config_file=...)`,
keep the 0.1.x behaviour. They return a `LegacyGloveExpert` whose
`get_angles()` returns six normalised angles, and emit a `DeprecationWarning`.
The Ruiyan and Aoyi driver imports and constructor arguments are unchanged.

## Ruiyan hand driver

```python
from rlinf_dexhand.ruiyan import RuiyanHandDriver

hand = RuiyanHandDriver(port="/dev/ttyUSB0")
hand.initialize()
state = hand.get_state()            # np.ndarray (6,), [0, 1]
detail = hand.get_detailed_state()  # per-motor feedback and health
hand.command(state)
hand.shutdown()
```

- Feedback is ordered by the configured `motor_ids`, not by the order in which
  replies arrive. Unknown IDs, empty replies and non-finite positions are
  ignored. A missing motor keeps its last position, with velocity and current
  reported as zero.
- Partial serial reads keep the incomplete tail frame. Frames are checked for
  header, direction, length, command and checksum. A corrupt frame is skipped
  byte by byte without flushing the buffer.
- `get_detailed_state()["feedback_valid"]` is true only when every configured
  motor reported a valid position within the last 0.5 s. `missing_motor_ids`,
  `stale_motor_ids` and `feedback_age_s_by_motor` identify the motors that are
  missing or stale.
- `command_interval_s` (default 1 ms) sets the delay after each motor write.
  The port is opened exclusively with a 0.1 s write timeout, and short writes
  raise.

## Aoyi hand driver

```python
from rlinf_dexhand.aoyi import AoyiHandDriver

hand = AoyiHandDriver(port="/dev/ttyUSB0")
```

## Development

```bash
pip install -e ".[test,glove]"
pytest -q tests
```

The tests use simulated serial I/O and need no hardware.
