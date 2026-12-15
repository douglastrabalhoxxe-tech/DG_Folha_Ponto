import io
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sync_kaggle
from kaggle_runner import extract, parse_junit_counts, validate_coverage_meta
from sync_kaggle import archive_path_allowed, contains_secret, validate_result


class Policy(unittest.TestCase):
    def setUp(self):
        self.meta = {
            "nonce": "n",
            "commit": "c",
            "archive_sha256": "h",
            "branch": "teste",
            "min_cov": 80,
        }
        self.result = {
            **self.meta,
            "ok": True,
            "pytest_exit": 0,
            "coverage": 90,
            "branch_coverage": 90,
            "test_counts": {
                "tests": 1,
                "failures": 0,
                "errors": 0,
                "skipped": 0,
                "xfailed": 0,
                "xpassed": 0,
                "deselected": 0,
            },
        }

    def test_accepts_valid_result(self):
        validate_result(self.meta, self.result)
        validate_result(
            self.meta,
            {**self.result, "coverage": self.meta["min_cov"], "branch_coverage": self.meta["min_cov"]},
        )

    def test_runner_requires_canonical_coverage_metadata(self):
        meta = {
            "cov_target": ",".join(sync_kaggle.COV_TARGETS),
            "min_cov": sync_kaggle.MIN_COV,
        }
        validate_coverage_meta(meta)
        for key, value in [("cov_target", "app"), ("min_cov", 80)]:
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                validate_coverage_meta({**meta, key: value})

    def test_rejects_invalid_result_fields(self):
        for key, value in [
            ("coverage", 79),
            ("branch_coverage", 79),
            ("coverage", float("nan")),
            ("branch_coverage", float("nan")),
            ("commit", "other"),
            ("ok", False),
            ("pytest_exit", 1),
            ("archive_sha256", "other"),
        ]:
            with self.subTest(key=key), self.assertRaises(SystemExit):
                validate_result(self.meta, {**self.result, key: value})

    def test_rejects_zero_tests_and_nonzero_skip_counts(self):
        for key in self.result["test_counts"]:
            counts = dict(self.result["test_counts"])
            counts[key] = 0 if key == "tests" else 1
            with self.subTest(key=key), self.assertRaises(SystemExit):
                validate_result(self.meta, {**self.result, "test_counts": counts})

    def test_archive_path_policy_excludes_secrets_and_keeps_source(self):
        allowed = (
            "app.py",
            "tests/test_login.py",
            ".env.example",
        )
        excluded = (
            "../outside.txt",
            "/absolute/path",
            "dados/folha_ponto.db",
            "config/segredos/token.json",
            "config/ssl/server.pem",
            "runtime/keys/signing.jks",
            "access_token",
            "config.ini",
        )
        for path in allowed:
            with self.subTest(path=path):
                self.assertTrue(archive_path_allowed(path))
        for path in excluded:
            with self.subTest(path=path):
                self.assertFalse(archive_path_allowed(path))

    def test_build_stage_archives_only_safe_committed_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            subprocess.run(
                ["git", "init", "--quiet", "--initial-branch=teste"],
                cwd=repo,
                check=True,
            )
            subprocess.run(["git", "config", "user.name", "Pre-CI Test"], cwd=repo, check=True)
            subprocess.run(
                ["git", "config", "user.email", "pre-ci@example.invalid"],
                cwd=repo,
                check=True,
            )
            (repo / ".gitignore").write_text("untracked-secret.txt\n", encoding="utf-8")
            files = {
                "app.py": "app = True\n",
                ".env.example": "KEY=replace-me\n",
                ".env": "SYNTHETIC_SECRET\n",
                "config.ini": "SYNTHETIC_CONFIG\n",
                "folhaponto-release.jks": "SYNTHETIC_KEYSTORE\n",
                "config/ssl/server.pem": "SYNTHETIC_CERTIFICATE\n",
                "dados/sample.db": "SYNTHETIC_DATABASE\n",
            }
            for name, content in files.items():
                path = repo / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            subprocess.run(
                ["git", "add", "-f", ".gitignore", "app.py", ".env.example"],
                cwd=repo,
                check=True,
            )
            subprocess.run(
                ["git", "add", "-f", ".env", "config.ini", "folhaponto-release.jks",
                 "config/ssl/server.pem", "dados/sample.db"],
                cwd=repo,
                check=True,
            )
            subprocess.run(["git", "commit", "--quiet", "-m", "synthetic fixture"], cwd=repo, check=True)
            (repo / "untracked-secret.txt").write_text("NOT_COMMITTED\n", encoding="utf-8")

            old_root, old_user = sync_kaggle.ROOT, sync_kaggle.KAGGLE_USER
            try:
                sync_kaggle.ROOT = repo
                sync_kaggle.KAGGLE_USER = "synthetic-user"
                dataset, _, meta = sync_kaggle.build_stage(
                    SimpleNamespace(
                        cov_target=sync_kaggle.COV_TARGET,
                        min_cov=sync_kaggle.MIN_COV,
                    ),
                    "teste",
                )
                with tarfile.open(dataset / "project.tar.gz", "r:gz") as archive:
                    members = {member.name for member in archive.getmembers()}
                self.assertIn("app.py", members)
                self.assertIn(".env.example", members)
                self.assertTrue(
                    {
                        ".env",
                        "config.ini",
                        "folhaponto-release.jks",
                        "config/ssl/server.pem",
                        "dados/sample.db",
                        "untracked-secret.txt",
                    }.isdisjoint(members)
                )
                self.assertEqual(meta["maxfail"], 50)
                self.assertEqual(meta["cov_target"], sync_kaggle.COV_TARGET)
                self.assertEqual(meta["min_cov"], 100)
                self.assertEqual(json.loads((dataset / "meta.json").read_text())["branch"], "teste")
            finally:
                sync_kaggle.ROOT, sync_kaggle.KAGGLE_USER = old_root, old_user

    def test_secret_scanner_detects_tokens_and_private_keys(self):
        self.assertTrue(contains_secret(b"-----BEGIN RSA PRIVATE KEY-----"))
        self.assertTrue(contains_secret(b"KGAT_" + b"A" * 24))
        self.assertFalse(contains_secret(b"synthetic test data"))

    def test_archive_extraction_rejects_parent_traversal(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            archive_path = root / "unsafe.tar.gz"
            with tarfile.open(archive_path, "w:gz") as archive:
                info = tarfile.TarInfo("../outside.txt")
                info.size = 1
                archive.addfile(info, fileobj=io.BytesIO(b"x"))
            with self.assertRaisesRegex(RuntimeError, "Entrada TAR insegura"):
                extract(archive_path, root / "extracted")

    def test_parse_junit_counts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            junit = Path(temp_dir) / "junit.xml"
            junit.write_text(
                '<testsuites><testsuite tests="4" failures="1" errors="0" skipped="2"/></testsuites>',
                encoding="utf-8",
            )
            self.assertEqual(
                parse_junit_counts(junit),
                {"tests": 4, "failures": 1, "errors": 0, "skipped": 2},
            )
