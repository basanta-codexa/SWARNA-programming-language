const { execFileSync } = require("child_process");
const vscode = require("vscode");
const { LanguageClient, TransportKind } = require("vscode-languageclient/node");

let client;

/**
 * Find a way to start the SWARNA language server.
 *
 * Order: the configured path, the standalone `swarna` binary on PATH, then the
 * installed Python package. Every option runs the same server on stdio.
 */
function resolveServer() {
  const configured = vscode.workspace
    .getConfiguration("swarna")
    .get("server.path", "")
    .trim();
  if (configured) {
    return { command: configured, args: ["lsp"] };
  }

  const binaryNames =
    process.platform === "win32" ? ["swarna.exe", "swarna"] : ["swarna"];
  for (const name of binaryNames) {
    try {
      execFileSync(name, ["--version"], { stdio: "ignore" });
      return { command: name, args: ["lsp"] };
    } catch (error) {
      // Try the next candidate.
    }
  }

  const python = process.platform === "win32" ? "python" : "python3";
  return { command: python, args: ["-m", "swarna", "lsp"] };
}

function activate(context) {
  const { command, args } = resolveServer();
  const serverOptions = {
    run: { command, args, transport: TransportKind.stdio },
    debug: { command, args, transport: TransportKind.stdio },
  };
  const clientOptions = {
    documentSelector: [{ scheme: "file", language: "swarna" }],
    synchronize: {
      fileEvents: vscode.workspace.createFileSystemWatcher("**/*.sw"),
    },
    outputChannelName: "SWARNA Language Server",
  };

  client = new LanguageClient(
    "swarna",
    "SWARNA Language Server",
    serverOptions,
    clientOptions
  );
  client.start();
}

function deactivate() {
  if (!client) {
    return undefined;
  }
  const stopping = client;
  client = undefined;
  return stopping.stop();
}

module.exports = { activate, deactivate, resolveServer };
