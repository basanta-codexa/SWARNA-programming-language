const PYODIDE_VERSION = "0.27.7";
const PYODIDE_BASE = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;
const SOURCE_ROOT = "/home/pyodide/swarna_src";

const editor = document.getElementById("editor");
const output = document.getElementById("output");
const status = document.getElementById("status");
const runButton = document.getElementById("run");
const engine = document.getElementById("engine");

let runJson = null;
let examples = null;
let busy = false;

function loadScript(url) {
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = url;
    script.onload = resolve;
    script.onerror = () => reject(new Error(`Could not load ${url}`));
    document.head.appendChild(script);
  });
}

function setStatus(message, ready = false) {
  status.textContent = message;
  status.classList.toggle("ready", ready);
  status.classList.toggle("failed", !ready && message.startsWith("Could not"));
}

function show(example) {
  if (!examples) {
    return;
  }
  editor.value = examples[example] ?? examples.csv;
  editor.dispatchEvent(new Event("input"));
}

function render(result) {
  output.classList.toggle("error", !result.ok);
  if (result.ok) {
    output.textContent = result.output || "(no output)";
  } else {
    output.textContent = result.error;
  }
}

async function boot() {
  try {
    setStatus("Loading the Python runtime…");
    await loadScript(`${PYODIDE_BASE}pyodide.js`);
    const pyodide = await loadPyodide({ indexURL: PYODIDE_BASE });

    setStatus("Installing SWARNA…");
    const response = await fetch("swarna_sources.json");
    if (!response.ok) {
      throw new Error(
        "Could not find swarna_sources.json. Run `python scripts/build_playground.py` and serve this folder over HTTP.",
      );
    }
    const manifest = await response.json();
    const exampleResponse = await fetch("examples.json");
    if (!exampleResponse.ok) {
      throw new Error("Could not find examples.json.");
    }
    examples = await exampleResponse.json();
    editor.value = examples.csv;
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
    runButton.disabled = false;
    setStatus(`SWARNA ${manifest.version} is ready`, true);
    run();
  } catch (error) {
    setStatus(`Could not load the runtime: ${error.message}`, false);
    console.error(error);
  }
}

async function run() {
  if (!runJson || busy) {
    return;
  }
  busy = true;
  runButton.disabled = true;
  runButton.classList.add("running");
  try {
    const result = JSON.parse(runJson(editor.value, engine.value));
    render(result);
  } catch (error) {
    render({ ok: false, error: `internal error: ${error}` });
  } finally {
    busy = false;
    runButton.disabled = false;
    runButton.classList.remove("running");
  }
}

document.querySelectorAll(".example").forEach((button) => {
  button.addEventListener("click", () => {
    document
      .querySelectorAll(".example")
      .forEach((other) => other.classList.toggle("active", other === button));
    show(button.dataset.example);
    run();
  });
});

runButton.addEventListener("click", run);

document.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    run();
  }
});

editor.addEventListener("input", () => {
  output.textContent = "";
  output.classList.remove("error");
});

document.querySelector('[data-example="csv"]').classList.add("active");
editor.value = "Loading…";
boot();
