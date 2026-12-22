import re
import unittest
from pathlib import Path

import swarna


ROOT = Path(__file__).resolve().parents[1]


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
        self.assertEqual(release.count("    needs: ci\n"), 2)
        self.assertIn("    needs: [ci, build, extension]\n", release)
        self.assertIn("    needs: [ci, build, extension, attest]\n", release)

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
