const PYODIDE_VERSION = "0.27.7";
const PYODIDE_BASE = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;
const SOURCE_ROOT = "/home/pyodide/swarna_src";
const DEFAULT_MAX_STEPS = 100000;
const DEFAULT_MAX_OUTPUT_CHARS = 50000;
const DEFAULT_MAX_RANGE_SIZE = 100000;

let runJson = null;

function postStatus(message) {
  self.postMessage({ type: "status", message });
}

async function boot() {
  postStatus("Loading the Python runtime…");
  importScripts(`${PYODIDE_BASE}pyodide.js`);
  const pyodide = await loadPyodide({ indexURL: PYODIDE_BASE });

  postStatus("Installing SWARNA…");
  const response = await fetch(
    new URL("swarna_sources.json", self.location.href).href,
  );
  if (!response.ok) {
    throw new Error(
      "Could not find swarna_sources.json. Run `python scripts/build_playground.py` and serve this folder over HTTP.",
    );
  }
  const manifest = await response.json();
  pyodide.FS.mkdirTree(SOURCE_ROOT);
  for (const [path, text] of Object.entries(manifest.files)) {
    const full = `${SOURCE_ROOT}/${path}`;
    const parent = full.slice(0, full.lastIndexOf("/"));
    pyodide.FS.mkdirTree(parent);
    pyodide.FS.writeFile(full, text, { encoding: "utf8" });
  }

  pyodide.runPython(
    [
      "import sys",
      `sys.path.insert(0, ${JSON.stringify(SOURCE_ROOT)})`,
      "from swarna.playground import run_json",
    ].join("\n"),
  );
  runJson = pyodide.globals.get("run_json");
  self.postMessage({ type: "ready", version: manifest.version });
}

function runProgram(message) {
  const id = message.id;
  try {
    const maxSteps = Number.isInteger(message.maxSteps)
      ? message.maxSteps
      : DEFAULT_MAX_STEPS;
    const maxOutputChars = Number.isInteger(message.maxOutputChars)
      ? message.maxOutputChars
      : DEFAULT_MAX_OUTPUT_CHARS;
    const maxRangeSize = Number.isInteger(message.maxRangeSize)
      ? message.maxRangeSize
      : DEFAULT_MAX_RANGE_SIZE;
    const result = JSON.parse(
      runJson(
        message.source,
        message.engine,
        maxSteps,
        maxOutputChars,
        maxRangeSize,
      ),
    );
    self.postMessage({ type: "result", id, result });
  } catch (error) {
    self.postMessage({
      type: "result",
      id,
      result: { ok: false, error: `internal error: ${error}` },
    });
  }
}

self.onmessage = (event) => {
  const message = event.data;
  if (!message || message.type !== "run") {
    return;
  }
  if (!runJson) {
    self.postMessage({
      type: "result",
      id: message.id,
      result: { ok: false, error: "The SWARNA runtime is not ready." },
    });
    return;
  }
  runProgram(message);
};

boot().catch((error) => {
  const message = error && error.message ? error.message : String(error);
  self.postMessage({ type: "boot-error", message });
});
