# SWARNA playground

A static page that runs the real SWARNA checker and both execution engines in
the browser through [Pyodide](https://pyodide.org/). Visitors can edit a
program, run it, and read the same diagnostics the command line prints,
including the exact cell of a bad CSV value.

## Run it locally

From the repository root:

```bash
python scripts/build_playground.py
python -m http.server -d playground 8000
```

Open <http://localhost:8000>. The page must be served over HTTP; opening
`index.html` from disk blocks the fetches it needs.

## How it works

- `scripts/build_playground.py` writes `swarna_sources.json`, a copy of the
  `compiler`, `runtime`, and `swarna` Python modules.
- `app.js` loads Pyodide, writes those files into its virtual filesystem, and
  imports `swarna.playground`.
- `swarna/playground.py` runs the source and returns JSON with either the
  printed output or a rendered diagnostic.
- `examples.json` holds the programs behind the example buttons. Tests run the
  same file, so the browser and the test suite cannot drift apart.

Regenerate the manifest after changing a Python source file. The test
`tests/test_playground.py` fails when it is stale:

```bash
python scripts/build_playground.py --check
```

## Hosting

The folder is self-contained apart from the Pyodide CDN. The
[Pages workflow](../.github/workflows/pages.yml) regenerates
`swarna_sources.json`, uploads `playground/`, and deploys on every push to
`main` that touches the page or a Python source it embeds.

The live page is <https://basanta-codexa.github.io/SWARNA-programming-language/>.

The manifest adds a few hundred kilobytes to the repository. Keeping it
committed means a local checkout works without a build step.

If Pages is ever disabled, re-enable it with `build_type: workflow` and run the
workflow from the Actions tab.
