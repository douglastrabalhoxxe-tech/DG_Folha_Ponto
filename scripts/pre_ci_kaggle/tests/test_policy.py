import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kaggle_runner
import prepare_offline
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
            ("nonce", "stale"),
            ("branch", "main"),
            ("coverage", 101),
            ("branch_coverage", float("inf")),
            ("skip_violation", True),
            ("pytest_exit", False),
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
            "nested/kaggle.json",
            "tests/credentials.json",
            ".git/config",
            ".env.local",
            "dados/sample.sqlite3",
            "runtime/backups/database.db.enc",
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
            repo = Path(temp_dir) / "repo"
            repo.mkdir()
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

            stage_root = Path(temp_dir) / "staging"
            stage_root.mkdir()
            unrelated = stage_root / "other-run"
            unrelated.mkdir()
            sentinel = unrelated / "keep.txt"
            sentinel.write_bytes(b"other")
            args = SimpleNamespace(cov_target=sync_kaggle.COV_TARGET, min_cov=sync_kaggle.MIN_COV)
            with patch.multiple(
                sync_kaggle, ROOT=repo, KAGGLE_USER="synthetic-user", STAGE_ROOT=stage_root
            ):
                dataset, kernel, meta = sync_kaggle.build_stage(args, "teste")
                self.assertTrue(dataset.parent.is_relative_to(stage_root))
                self.assertEqual(dataset.parent, kernel.parent)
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
                digest = hashlib.sha256((dataset / "project.tar.gz").read_bytes()).hexdigest()
                self.assertEqual(meta["archive_sha256"], digest)
                ds = json.loads((dataset / "dataset-metadata.json").read_text())
                kn = json.loads((kernel / "kernel-metadata.json").read_text())
                self.assertIs(ds["isPrivate"], True)
                self.assertIs(kn["is_private"], True)
                for name in ("enable_internet", "enable_gpu", "enable_tpu"):
                    self.assertIs(kn[name], False)
                self.assertEqual(ds["id"], meta["dataset_ref"])
                self.assertEqual(kn["id"], meta["kernel_ref"])
                self.assertEqual(kn["dataset_sources"], [ds["id"]])
                for name in ("competition_sources", "kernel_sources", "model_sources"):
                    self.assertEqual(kn[name], [])
                other, _, other_meta = sync_kaggle.build_stage(args, "teste")
                for name in ("nonce", "dataset_ref", "kernel_ref"):
                    self.assertNotEqual(meta[name], other_meta[name])
                sync_kaggle.cleanup_stage(dataset.parent)
                self.assertFalse(dataset.parent.exists())
                self.assertTrue((other / "meta.json").is_file())
                sync_kaggle.cleanup_stage(other.parent)
                self.assertFalse(other.parent.exists())
                with self.assertRaises(SystemExit):
                    sync_kaggle.cleanup_stage(unrelated)
                self.assertEqual(sentinel.read_bytes(), b"other")

    def test_forbidden_branches_cannot_override_policy(self):
        for branch in ("main", "master", "HEAD"):
            with (
                self.subTest(branch=branch),
                patch.object(sync_kaggle, "git", return_value=branch),
                self.assertRaises(SystemExit),
            ):
                sync_kaggle.validate_branch_policy(branch)

    def test_offline_install_uses_only_local_hash_pinned_dependencies(self):
        command = kaggle_runner.install_command(Path("python"))
        for option in ("--no-index", "--require-hashes", "--no-build-isolation"):
            self.assertIn(option, command)
        self.assertIn("--find-links", command)
        self.assertEqual(Path(command[command.index("--find-links") + 1]), kaggle_runner.OFFLINE / "wheels")
        self.assertFalse(any("://" in str(arg) for arg in command))

    def test_wheel_download_checks_hashes_and_does_not_resolve_dependencies(self):
        command = prepare_offline.wheel_command(Path("wheels"))
        for option in ("download", "--require-hashes", "--only-binary=:all:", "--no-deps"):
            self.assertIn(option, command)

    def test_offline_bundle_rejects_invalid_hash_and_unsafe_entries(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            bundle = root / "offline.tar"
            dest = root / "extracted"
            with tarfile.open(bundle, "w") as archive:
                info = tarfile.TarInfo("../outside.txt")
                info.size = 1
                archive.addfile(info, fileobj=io.BytesIO(b"x"))
            with self.assertRaisesRegex(RuntimeError, "SHA-256 offline divergente"):
                kaggle_runner.extract_offline(bundle, dest, "0" * 64)
            self.assertFalse((root / "outside.txt").exists())
            digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
            with self.assertRaisesRegex(RuntimeError, "Entrada TAR insegura"):
                kaggle_runner.extract_offline(bundle, dest, digest)
            self.assertFalse((root / "outside.txt").exists())

    def test_secret_scanner_detects_tokens_and_private_keys(self):
        self.assertTrue(contains_secret(b"-----BEGIN RSA " + b"PRIVATE KEY-----"))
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
