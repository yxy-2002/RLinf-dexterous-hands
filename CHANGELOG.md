# Changelog

## 0.2.0

### Added
- Glove-to-hand pipeline (`rlinf_dexhand.pipeline`): `PSIGloveDriver` for the
  21-channel `psiglove_1` and 22-channel `psiglove_2` frame layouts, and
  `channel_linear` retargeting to the Ruiyan hand.
- `load_config` also accepts an already-loaded mapping with the `glove`,
  `retargeting` and `hand` sections. The mapping is copied, and relative
  `*_file` paths in it resolve against the working directory.
- Example `psiglove_1` and `psiglove_2` Ruiyan pipeline configs, with
  reference `psiglove_2` calibration, shipped with the package and loadable
  as `builtin:psiglove_1_ruiyan_left` and `builtin:psiglove_2_ruiyan_left`.
- `GloveExpert(pipeline_config=...)`: background reader that drops bad frames,
  keeps the last valid target, reconnects after serial errors (resetting the
  retargeter's filter state for each new generation) and reports health
  through `get_state()`.
- Ruiyan feedback aligned by motor ID, with `feedback_valid`,
  `missing_motor_ids`, `stale_motor_ids` and per-motor feedback ages in
  `get_detailed_state()`, plus the `command_interval_s` option.

### Changed
- PyYAML is now a core dependency. Python 3.10 or newer is required.

### Compatibility
- `GloveExpert(left_port=..., right_port=..., frequency=..., config_file=...)`
  still works. It returns a `LegacyGloveExpert` and emits a
  `DeprecationWarning`.

## 0.1.0

- Initial release: Ruiyan and Aoyi hand drivers, PSI data-glove reader.
