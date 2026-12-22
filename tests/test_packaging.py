import contextlib
import importlib.util
import io
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import swarna


ROOT = Path(__file__).resolve().parents[1]


def _load_script(name):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"swarna_{name}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class TestPackaging(unittest.TestCase):
    def test_build_backend_supports_pep639_license_fields(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("setuptools>=77", text)
        self.assertIn('license = "MIT"', text)
        self.assertIn('license-files = ["LICENSE"]', text)

    def test_version_has_one_source(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('dynamic = ["version"]', text)
        self.assertIn('version = {attr = "swarna.__version__"}', text)
        self.assertIsNone(re.search(r'(?m)^version\s*=\s*"', text))
        self.assertTrue(re.fullmatch(r"\d+\.\d+\.\d+", swarna.__version__))

    def test_changelog_records_the_current_version(self):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertRegex(
            changelog,
            rf"(?m)^## \[{re.escape(swarna.__version__)}\] ",
        )

    def test_ci_matrix_covers_supported_platforms(self):
        text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for platform in ("ubuntu-latest", "windows-latest", "macos-latest"):
            with self.subTest(platform=platform):
                self.assertIn(platform, text)
        self.assertIn("macos-15-intel", text)
        for version in ("3.10", "3.11", "3.12", "3.13", "3.14"):
            with self.subTest(version=version):
                self.assertIn(f'"{version}"', text)
        self.assertIn("runs-on: ${{ matrix.os }}", text)

    def test_ci_builds_and_smoke_tests_package(self):
        text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("python -m build", text)
        self.assertIn("python -m pip install dist/*.whl", text)
        self.assertIn("swarna --version", text)
        self.assertIn('swarna --run "print(1 + 2)"', text)

    def test_console_script_is_declared(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("swarna = \"swarna.__main__:main\"", text)

    def test_coverage_is_a_dev_dependency_and_ci_gate(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("[dependency-groups]", pyproject)
        self.assertIn('dev = ["coverage>=7"]', pyproject)

        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("python -m pip install coverage", ci)
        self.assertIn("--source=swarna,swarna_lsp", ci)
        self.assertIn("--fail-under=90", ci)

    def test_standalone_build_files_exist(self):
        for relative in (
            "packaging/entry.py",
            "packaging/swarna.spec",
            "scripts/build_binary.py",
            "scripts/smoke_binary.py",
        ):
            with self.subTest(path=relative):
                self.assertTrue((ROOT / relative).is_file())

    def test_build_dependency_is_declared(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("[project.optional-dependencies]", text)
        self.assertIn("pyinstaller", text.lower())

    def test_release_workflow_ships_four_platforms(self):
        text = (ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        for asset in (
            "swarna-linux-x86_64",
            "swarna-macos-arm64",
            "swarna-macos-x86_64",
            "swarna-windows-x86_64.exe",
        ):
            with self.subTest(asset=asset):
                self.assertIn(asset, text)
        self.assertIn("macos-15-intel", text)
        self.assertIn("softprops/action-gh-release", text)

    def test_installers_reference_release_assets(self):
        for name in ("install.sh", "install.ps1"):
            with self.subTest(installer=name):
                text = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn("releases/download", text)
                self.assertIn("SWARNA", text)

    def test_shell_installer_covers_both_macos_architectures(self):
        text = (ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn("swarna-linux-x86_64", text)
        self.assertIn("swarna-macos-arm64", text)
        self.assertIn("swarna-macos-x86_64", text)
        self.assertNotIn("no prebuilt binary for Intel macOS", text)

    def test_installers_verify_release_checksums_before_installing(self):
        shell = (ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn("SHA256SUMS", shell)
        self.assertIn("sha256sum", shell)
        self.assertIn("shasum -a 256", shell)
        self.assertIn("checksum verification failed", shell)
        self.assertLess(
            shell.index("checksum verification failed"),
            shell.index('mv "$tmp_dir/$asset"'),
        )

        powershell = (ROOT / "install.ps1").read_text(encoding="utf-8")
        self.assertIn("SHA256SUMS", powershell)
        self.assertIn("Get-FileHash", powershell)
        self.assertIn("Checksum verification failed", powershell)
        self.assertLess(
            powershell.index("Checksum verification failed"),
            powershell.index("Move-Item"),
        )

    def test_release_workflow_supports_optional_signing_and_provenance(self):
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        for secret in (
            "WINDOWS_CERTIFICATE",
            "WINDOWS_CERTIFICATE_PASSWORD",
            "MACOS_CERTIFICATE",
            "MACOS_CERTIFICATE_PASSWORD",
            "MACOS_SIGNING_IDENTITY",
            "MACOS_NOTARY_APPLE_ID",
            "MACOS_NOTARY_TEAM_ID",
            "MACOS_NOTARY_PASSWORD",
        ):
            with self.subTest(secret=secret):
                self.assertIn(secret, release)
        for command in (
            "signtool",
            "codesign",
            "notarytool",
            "actions/attest",
            "attestations: write",
            "id-token: write",
        ):
            with self.subTest(command=command):
                self.assertIn(command, release)
        self.assertIn("leaving the binary unsigned", release)
        self.assertIn("if: runner.os == 'Windows'", release)
        self.assertIn("if: runner.os == 'macOS'", release)
        self.assertLess(
            release.index("Sign Windows binary"),
            release.index("Upload artifact"),
        )
        self.assertLess(
            release.index("Sign and notarize macOS binary"),
            release.index("Upload artifact"),
        )

    def test_smoke_binary_program_runs_on_both_engines(self):
        smoke_binary = _load_script("smoke_binary")
        with tempfile.TemporaryDirectory() as temp:
            program = Path(temp) / "smoke.sw"
            program.write_text(smoke_binary.PROGRAM, encoding="utf-8")
            for engine_flag in ("--run", "--vm"):
                with self.subTest(engine=engine_flag):
                    result = subprocess.run(
                        [sys.executable, "-m", "swarna", engine_flag, str(program)],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(
                        result.stdout.splitlines(), smoke_binary.EXPECTED_OUTPUT
                    )

    def test_smoke_binary_checks_version_and_engine_output(self):
        smoke_binary = _load_script("smoke_binary")
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(temp) / (
                "swarna.exe" if sys.platform == "win32" else "swarna"
            )
            binary.write_text("placeholder", encoding="utf-8")
            calls = []

            def fake_run(command, **kwargs):
                calls.append(command)
                if "--version" in command:
                    return subprocess.CompletedProcess(
                        command, 0, "swarna 0.9.0\n", ""
                    )
                if "--check" in command:
                    return subprocess.CompletedProcess(command, 0, "", "")
                if "--run" in command or "--vm" in command:
                    return subprocess.CompletedProcess(
                        command,
                        0,
                        "\n".join(smoke_binary.EXPECTED_OUTPUT) + "\n",
                        "",
                    )
                raise AssertionError(command)

            with mock.patch.object(
                smoke_binary.subprocess, "run", side_effect=fake_run
            ):
                version = smoke_binary.smoke_test(
                    binary, expected_version="0.9.0"
                )
                self.assertEqual(version, "swarna 0.9.0")
                self.assertEqual(len(calls), 4)
                with self.assertRaisesRegex(
                    smoke_binary.SmokeTestError, "expected"
                ):
                    smoke_binary.smoke_test(binary, expected_version="1.0.0")

            def fake_bad_output(command, **kwargs):
                if "--version" in command:
                    return subprocess.CompletedProcess(
                        command, 0, "swarna 0.9.0\n", ""
                    )
                if "--check" in command:
                    return subprocess.CompletedProcess(command, 0, "", "")
                return subprocess.CompletedProcess(command, 0, "wrong\n", "")

            with mock.patch.object(
                smoke_binary.subprocess, "run", side_effect=fake_bad_output
            ):
                with self.assertRaisesRegex(
                    smoke_binary.SmokeTestError, "printed"
                ):
                    smoke_binary.smoke_test(binary)

            def fake_failure(command, **kwargs):
                return subprocess.CompletedProcess(command, 1, "", "boom")

            with mock.patch.object(
                smoke_binary.subprocess, "run", side_effect=fake_failure
            ):
                with self.assertRaisesRegex(
                    smoke_binary.SmokeTestError, "failed: boom"
                ):
                    smoke_binary.smoke_test(binary)

            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(
                    smoke_binary.main([str(Path(temp) / "missing")]), 1
                )

    def test_release_smoke_tests_every_packaged_binary(self):
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("python scripts/smoke_binary.py", release)
        self.assertIn('--expected-version "${RELEASE_TAG#v}"', release)
        self.assertIn('"release/${{ matrix.asset }}"', release)
        self.assertLess(
            release.index("Smoke test release binary"),
            release.index("Upload artifact"),
        )
        self.assertLess(
            release.index("Sign and notarize macOS binary"),
            release.index("Smoke test release binary"),
        )
        build_binary = (ROOT / "scripts" / "build_binary.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("from smoke_binary import", build_binary)
        self.assertIn("smoke_test(binary)", build_binary)


    def test_release_packages_vscode_extension(self):
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("swarna-vscode.vsix", release)
        self.assertIn("editors/vscode", release)
        self.assertIn("npm ci", release)
        self.assertIn("npx vsce package", release)
        self.assertIn("vs code extension", ci)
        release_docs = (ROOT / "docs" / "RELEASE_PROCESS.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("swarna-vscode.vsix", release_docs)

    def test_editor_docs_link_the_packaged_extension(self):
        text = (ROOT / "docs" / "EDITOR_SUPPORT.md").read_text(encoding="utf-8")
        self.assertIn("swarna-vscode.vsix", text)
        self.assertIn("code --install-extension", text)

    def test_release_publishes_checksums(self):
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("sha256sum", release)
        self.assertIn("SHA256SUMS", release)

    def test_workflows_use_least_privilege_permissions(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("permissions:\n  contents: read", ci)
        self.assertNotIn("write", ci)

        pages = (ROOT / ".github" / "workflows" / "pages.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("permissions:\n  contents: read", pages)
        self.assertNotIn("permissions:\n  contents: read\n  pages: write", pages)
        build_job, deploy_job = pages.split("  deploy:\n", 1)
        self.assertNotIn("write", build_job)
        self.assertIn("permissions:\n      pages: write\n      id-token: write", deploy_job)

        release = (ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("permissions:\n  contents: read", release)
        self.assertEqual(release.count("contents: write"), 1)
        release_job = release.split("  release:\n", 1)[1]
        self.assertIn("permissions:\n      contents: write", release_job)
        self.assertNotIn("contents: write", release.split("  release:\n", 1)[0])
        self.assertNotIn("actions: read", release)
        self.assertNotIn("persist-credentials: true", release)

    def test_release_is_gated_on_successful_ci(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("  workflow_call:", ci)
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            "  ci:\n"
            "    name: CI gate\n"
            "    uses: ./.github/workflows/ci.yml\n",
            release,
        )
        self.assertEqual(release.count("    needs: [ci, validate]\n"), 2)
        self.assertIn("    needs: [ci, validate, build, extension]\n", release)
        self.assertIn(
            "    needs: [ci, validate, build, extension, attest]\n", release
        )

    def test_release_workflow_validates_tag_version_and_commit(self):
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("  validate:\n    name: validate release tag\n", release)
        self.assertIn("python scripts/validate_release.py", release)
        self.assertIn("fetch-depth: 0", release)
        self.assertIn("refs/remotes/origin/main", release)
        self.assertIn("ref: refs/tags/${{ inputs.version || github.ref_name }}", release)
        self.assertEqual(
            release.count("ref: refs/tags/${{ inputs.version || github.ref_name }}"),
            3,
        )
        self.assertTrue((ROOT / "scripts" / "validate_release.py").is_file())

    def test_validate_release_script_accepts_consistent_tag(self):
        validate_release = _load_script("validate_release")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "swarna").mkdir()
            (root / "swarna" / "__init__.py").write_text(
                '__version__ = "0.9.0"\n', encoding="utf-8"
            )
            self._git(root, "init")
            self._git(root, "config", "user.name", "Release Test")
            self._git(root, "config", "user.email", "release@example.com")
            self._git(root, "add", "swarna/__init__.py")
            self._git(root, "commit", "-m", "release")
            self._git(root, "tag", "v0.9.0")
            self._git(root, "update-ref", "refs/remotes/origin/main", "HEAD")

            info = validate_release.validate_release("v0.9.0", root=root)
            self.assertEqual(info.tag, "v0.9.0")
            self.assertEqual(info.version, "0.9.0")
            self.assertEqual(info.commit, self._git(root, "rev-parse", "HEAD"))

    def test_validate_release_script_rejects_bad_tags_and_versions(self):
        validate_release = _load_script("validate_release")
        with self.assertRaisesRegex(
            validate_release.ReleaseValidationError, "vMAJOR.MINOR.PATCH"
        ):
            validate_release.parse_tag("0.9.0")
        with self.assertRaisesRegex(
            validate_release.ReleaseValidationError, "vMAJOR.MINOR.PATCH"
        ):
            validate_release.parse_tag("v0.9")
        self.assertEqual(validate_release.parse_tag("v12.3.4"), "12.3.4")

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "swarna").mkdir()
            (root / "swarna" / "__init__.py").write_text(
                '__version__ = "0.9.0"\n', encoding="utf-8"
            )
            with self.assertRaisesRegex(
                validate_release.ReleaseValidationError,
                "does not match package version",
            ):
                validate_release.validate_release("v1.0.0", root=root)

    def test_validate_release_script_rejects_commit_mismatches(self):
        validate_release = _load_script("validate_release")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "swarna").mkdir()
            version_file = root / "swarna" / "__init__.py"
            version_file.write_text('__version__ = "0.9.0"\n', encoding="utf-8")
            self._git(root, "init")
            self._git(root, "config", "user.name", "Release Test")
            self._git(root, "config", "user.email", "release@example.com")
            self._git(root, "add", "swarna/__init__.py")
            self._git(root, "commit", "-m", "release")
            self._git(root, "tag", "v0.9.0")
            self._git(root, "update-ref", "refs/remotes/origin/main", "HEAD")

            version_file.write_text(
                '__version__ = "0.9.0"\n# next\n', encoding="utf-8"
            )
            self._git(root, "add", "swarna/__init__.py")
            self._git(root, "commit", "-m", "after tag")
            with self.assertRaisesRegex(
                validate_release.ReleaseValidationError,
                "does not match tag",
            ):
                validate_release.validate_release("v0.9.0", root=root)

            (root / "swarna" / "__init__.py").write_text(
                '__version__ = "0.9.1"\n', encoding="utf-8"
            )
            self._git(root, "add", "swarna/__init__.py")
            self._git(root, "commit", "-m", "release 0.9.1")
            with self.assertRaisesRegex(
                validate_release.ReleaseValidationError,
                "was not found locally",
            ):
                validate_release.validate_release("v0.9.1", root=root)

            self._git(root, "tag", "v0.9.1")
            with self.assertRaisesRegex(
                validate_release.ReleaseValidationError,
                "not an ancestor",
            ):
                validate_release.validate_release("v0.9.1", root=root)

    @staticmethod
    def _git(root, *args):
        result = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise AssertionError(
                f"git {' '.join(args)} failed: {result.stderr or result.stdout}"
            )
        return result.stdout.strip()

    def test_install_guide_documents_platforms(self):
        text = (ROOT / "docs" / "INSTALL.md").read_text(encoding="utf-8")
        for asset in (
            "swarna-linux-x86_64",
            "swarna-macos-arm64",
            "swarna-macos-x86_64",
            "swarna-windows-x86_64.exe",
        ):
            with self.subTest(asset=asset):
                self.assertIn(asset, text)
        self.assertIn("pipx install swarna", text)
        self.assertIn("swarna --version", text)
        self.assertIn("PATH", text)

    def test_signing_documentation_exists(self):
        text = (ROOT / "docs" / "SIGNING.md").read_text(encoding="utf-8")
        for secret in (
            "WINDOWS_CERTIFICATE",
            "MACOS_CERTIFICATE",
            "MACOS_NOTARY_APPLE_ID",
        ):
            with self.subTest(secret=secret):
                self.assertIn(secret, text)
        self.assertIn("codesign", text)
        self.assertIn("signtool", text)
        self.assertIn("unsigned", text)


if __name__ == "__main__":
    unittest.main()
