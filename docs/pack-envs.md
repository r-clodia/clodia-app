# Pack environments

Since clodia-platform#753, each installed pack has its own Python environment and its own Node prefix. The gateway builds and rebuilds them, and it starts every stdio backend of the pack inside them. Pack servers never see the gateway's interpreter: the backend gets no `PYTHONPATH`, and no gateway path is on its `sys.path`.

## Layout

The environments live under `packs/_env/<pack>/`, where `<pack>` is the pack name that its backends are stamped with:

- `env/` is the uv venv. It is created with `--relocatable` because it is built in `.staging/` and then moved into place.
- `env.lock` holds the resolved specs (`uv pip compile`), and `specs.in` holds the requested ones.
- `node/` is the `npm --prefix`. Its binaries are in `node/node_modules/.bin`, and git sources go in `node/src/<name>/`.
- `extra.json` holds the specs added with `packs.install_pip` / `packs.install_npm`. They are recorded only after the build succeeds.
- `fingerprint` is the hash of the specs and the base interpreter. The env is rebuilt only when it changes.

`_admin` is the environment of a backend mounted by hand without a pack stamp, and of plugins that no pack lists.

## What goes in

For every plugin listed in `packs/<pack>/pack.yaml`, the env includes the following. Each plugin declares its `requires` in its own manifest (`.claude-plugin/plugin.json` or `plugin.yaml`), and the import keeps `requires` as it is:

- `requires.pip` and `mcp/requirements.txt`, merged;
- `requires.npm`, installed with `--omit=dev --ignore-scripts`;
- `requires.node_git`, a list of `{name, repo: owner/name, ref: <40-hex commit>, path}`. Each entry is fetched with `--depth 1` from `https://github.com/<repo>`, and is refused unless `HEAD` equals `ref`. `npm ci --omit=dev --ignore-scripts` then runs in `path`.

A plugin with a `python`/`python3` stdio server that does not declare `mcp` gets `mcp>=1.2,<2`.

## When it is built

- **At gateway start, in the background.** The gateway builds every pack whose fingerprint changed, deletes the environments of packs that are no longer installed, and deletes the shared runtime used before #753 (`packs/_runtime`).
- **On `packs.install_pip` / `packs.install_npm`.** The `pack` argument is required. The orchestrator's pack setup passes all of a pack's packages in one call.
- **With `packages: []`.** The env is rebuilt from the declarations only. The pack setup uses this when a pack declares `requires.node_git` and no npm package (#763).

A build that fails leaves the previous environment in place.

## At spawn

- The pack's `env/bin` and `node/node_modules/.bin` come first on `PATH`, and `VIRTUAL_ENV` is set.
- A bare `python` or `python3` command becomes the env's interpreter.
- `${CLODIA_PACK_ENV}` in `command`, `args` or `env` resolves to `packs/_env/<pack>`.
- The environment is built from scratch, as before (#540).

## Configuration

| Variable | Meaning |
| --- | --- |
| `CLODIA_UV` | the uv binary; default `uv` on `PATH` (the app bundles one, #762) |
| `CLODIA_RUNTIME_PYTHON` | the base interpreter for envs; never the signed gateway binary |
| `CLODIA_PACK_INSTALL_TIMEOUT` | the timeout of each installer step, in seconds (default 600) |
