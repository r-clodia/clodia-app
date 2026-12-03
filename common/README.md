# clodia-common

Code shared by `gateway/` and `orchestrator/`. Both declare it as a path dependency (`[tool.uv.sources] clodia-common = { path = "../common" }`), so `uv sync` in either installs it from here.

The package was introduced by clodia-platform#749.

- `clodia_common.oslayer` holds the process primitives:
  - listing, trees, killing, the processes of a uid, and listeners, all through psutil;
  - the `BASE_PATH` for children.
  - It fails closed: when the platform does not allow a primitive, it raises `OSLayerUnsupported` instead of returning an empty answer.
- `clodia_common.paths` holds the data layout and is added by #750.

The tests live next to the code. The orchestrator suite loads them through `server/test_common.py`.
