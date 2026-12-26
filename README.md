# CallModal CLI

`cm`, the command line of [CallModal](https://callmodal.com), the voice AI platform.

| Package | Directory | What it is |
|---|---|---|
| [`callmodal-cli`](sdks/cli/README.md) on PyPI | `sdks/cli` | The command line itself (Python) |
| [`@callmodal/cli`](sdks/cli-npm/README.md) on npm | `sdks/cli-npm` | An `npx` launcher that runs the Python package through `uvx` or `pipx` |

```bash
uvx --from callmodal-cli cm --help
```

Docs: <https://docs.callmodal.com/sdks/cli/>

This repository is generated from CallModal's platform repository, so a pull request here is applied there and
arrives with the next sync. Issues are welcome.

## Licence

MIT, see [LICENSE](LICENSE).
