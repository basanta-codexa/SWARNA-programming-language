const RUN_TIMEOUT_MS = 5000;
const BOOT_TIMEOUT_MS = 60000;
const MAX_STEPS = 100000;
const MAX_OUTPUT_CHARS = 50000;
const MAX_RANGE_SIZE = 100000;
const WORKER_URL = "worker.js";

const editor = document.getElementById("editor");
const output = document.getElementById("output");
const status = document.getElementById("status");
const runButton = document.getElementById("run");
const cancelButton = document.getElementById("cancel");
const engine = document.getElementById("engine");

let examples = null;
let worker = null;
let workerReady = false;
let workerVersion = "";
let workerGeneration = 0;
let bootWaiter = null;
let activeRun = null;
let nextRunId = 1;

function setStatus(message, ready = false) {
  status.textContent = message;
  status.classList.toggle("ready", ready);
  status.classList.toggle("failed", !ready && message.startsWith("Could not"));
}

function updateControls() {
  runButton.disabled = activeRun !== null || !workerReady;
  runButton.classList.toggle("running", activeRun !== null);
  cancelButton.disabled = activeRun === null;
}

function clipOutput(text) {
  if (typeof text !== "string") {
    return "";
  }
  if (text.length <= MAX_OUTPUT_CHARS) {
    return text;
  }
  const marker = `\n… truncated ${text.length - MAX_OUTPUT_CHARS} characters`;
  if (marker.length >= MAX_OUTPUT_CHARS) {
    return text.slice(0, MAX_OUTPUT_CHARS);
  }
  return `${text.slice(0, MAX_OUTPUT_CHARS - marker.length)}${marker}`;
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
    output.textContent = clipOutput(result.output || "(no output)");
  } else {
    output.textContent = clipOutput(result.error || "Unknown error.");
  }
}

function destroyWorker() {
  workerGeneration += 1;
  workerReady = false;
  if (worker) {
    worker.onmessage = null;
    worker.onerror = null;
    worker.terminate();
    worker = null;
  }
  if (bootWaiter) {
    const waiter = bootWaiter;
    bootWaiter = null;
    clearTimeout(waiter.timer);
    waiter.reject(new Error("runtime stopped"));
  }
  updateControls();
}

function handleResult(message) {
  if (!activeRun || message.id !== activeRun.id) {
    return;
  }
  clearTimeout(activeRun.timer);
  activeRun = null;
  updateControls();
  render(
    message.result || { ok: false, error: "The runtime returned no result." },
  );
  if (workerReady) {
    setStatus(`SWARNA ${workerVersion} is ready`, true);
  }
}

function handleWorkerMessage(message) {
  if (!message || typeof message !== "object") {
    return;
  }
  if (message.type === "status") {
    setStatus(String(message.message || ""));
    return;
  }
  if (message.type === "ready") {
    workerReady = true;
    workerVersion = message.version || "";
    setStatus(`SWARNA ${workerVersion} is ready`, true);
    if (bootWaiter && bootWaiter.generation === workerGeneration) {
      const waiter = bootWaiter;
      bootWaiter = null;
      clearTimeout(waiter.timer);
      waiter.resolve(workerVersion);
    }
    updateControls();
    return;
  }
  if (message.type === "boot-error") {
    const errorMessage = message.message || "unknown error";
    const waiter =
      bootWaiter && bootWaiter.generation === workerGeneration
        ? bootWaiter
        : null;
    bootWaiter = null;
    destroyWorker();
    setStatus(`Could not load the runtime: ${errorMessage}`, false);
    if (waiter) {
      clearTimeout(waiter.timer);
      waiter.reject(new Error(errorMessage));
    }
    return;
  }
  if (message.type === "result") {
    handleResult(message);
  }
}

function spawnWorker() {
  destroyWorker();
  const generation = workerGeneration;
  let next;
  try {
    next = new Worker(WORKER_URL);
  } catch (error) {
    updateControls();
    const message = error && error.message ? error.message : String(error);
    return Promise.reject(new Error(message));
  }
  worker = next;
  const ready = new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      if (
        generation !== workerGeneration ||
        workerReady ||
        !bootWaiter ||
        bootWaiter.generation !== generation
      ) {
        return;
      }
      const waiter = bootWaiter;
      bootWaiter = null;
      destroyWorker();
      const message = `the browser runtime did not start within ${BOOT_TIMEOUT_MS / 1000} seconds`;
      setStatus(`Could not load the runtime: ${message}`, false);
      waiter.reject(new Error(message));
    }, BOOT_TIMEOUT_MS);
    bootWaiter = { generation, resolve, reject, timer };
  });
  next.onmessage = (event) => {
    if (generation !== workerGeneration) {
      return;
    }
    handleWorkerMessage(event.data);
  };
  next.onerror = (event) => {
    if (generation !== workerGeneration) {
      return;
    }
    const message = event.message || "worker failed to start";
    if (activeRun) {
      abortRun(
        `internal error: ${message}`,
        "The playground runtime failed and is restarting…",
      );
      return;
    }
    if (bootWaiter && bootWaiter.generation === generation) {
      const waiter = bootWaiter;
      bootWaiter = null;
      clearTimeout(waiter.timer);
      destroyWorker();
      setStatus(`Could not load the runtime: ${message}`, false);
      waiter.reject(new Error(message));
      return;
    }
    setStatus("The playground runtime failed and is restarting…");
    restartWorker();
  };
  updateControls();
  return ready;
}

function restartWorker() {
  return spawnWorker().catch((error) => {
    const message = error && error.message ? error.message : String(error);
    setStatus(`Could not restart the runtime: ${message}`, false);
    console.error(error);
  });
}

function abortRun(errorMessage, statusMessage) {
  const run = activeRun;
  if (!run) {
    return;
  }
  clearTimeout(run.timer);
  activeRun = null;
  render({ ok: false, error: errorMessage });
  setStatus(statusMessage);
  // Terminate the stuck worker so control returns even if Python cannot stop.
  restartWorker();
}

function run() {
  if (!worker || !workerReady || activeRun) {
    return;
  }
  const id = nextRunId++;
  const timer = setTimeout(() => {
    if (activeRun && activeRun.id === id) {
      abortRun(
        `Execution stopped after exceeding the ${RUN_TIMEOUT_MS / 1000} second playground deadline. Check for infinite loops or very large computations.`,
        "Execution deadline exceeded; restarting the runtime…",
      );
    }
  }, RUN_TIMEOUT_MS);
  activeRun = { id, timer };
  updateControls();
  setStatus("Running…");
  output.classList.remove("error");
  output.textContent = "Running…";
  try {
    worker.postMessage({
      type: "run",
      id,
      source: editor.value,
      engine: engine.value,
      maxSteps: MAX_STEPS,
      maxOutputChars: MAX_OUTPUT_CHARS,
      maxRangeSize: MAX_RANGE_SIZE,
    });
  } catch (error) {
    const message = error && error.message ? error.message : String(error);
    abortRun(
      `internal error: ${message}`,
      "The playground runtime failed and is restarting…",
    );
  }
}

async function loadExamples() {
  const response = await fetch("examples.json");
  if (!response.ok) {
    throw new Error("Could not find examples.json.");
  }
  examples = await response.json();
}

async function boot() {
  try {
    await loadExamples();
    editor.value = examples.csv;
    await spawnWorker();
    run();
  } catch (error) {
    setStatus(`Could not load the runtime: ${error.message}`, false);
    console.error(error);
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

cancelButton.addEventListener("click", () => {
  abortRun("Execution cancelled.", "Execution cancelled; restarting the runtime…");
});

document.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    run();
  } else if (event.key === "Escape" && activeRun) {
    event.preventDefault();
    abortRun("Execution cancelled.", "Execution cancelled; restarting the runtime…");
  }
});

editor.addEventListener("input", () => {
  output.textContent = "";
  output.classList.remove("error");
});

document.querySelector('[data-example="csv"]').classList.add("active");
editor.value = "Loading…";
boot();
