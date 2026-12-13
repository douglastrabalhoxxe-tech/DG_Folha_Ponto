"""Build info do DG Folha Ponto: versão, commit e branch exibidos na UI.

Ordem de precedência:
1. Arquivos do checkout (``VERSION``, ``.git/HEAD``...) — desenvolvimento local,
   incluindo worktrees do git (onde ``.git`` é um arquivo ``gitdir: ...``).
2. ``.build_info.json`` na raiz — gravado no build da imagem (Docker/Kiri),
   onde ``.git`` não existe por causa do ``.dockerignore``.
"""

from __future__ import annotations

import json
import os
import subprocess

FALLBACK_APP_VERSION = "0.0.0+sem-arquivo"


def _git_dir(base_dir: str) -> str:
    """Resolve o diretório .git real, suportando worktree (arquivo gitdir)."""
    git_path = os.path.join(base_dir, ".git")
    if os.path.isdir(git_path):
        return git_path
    if os.path.isfile(git_path):
        try:
            with open(git_path, encoding="utf-8") as git_file:
                content = git_file.read().strip()
        except OSError:
            return ""
        if content.startswith("gitdir:"):
            resolved = content.split(":", 1)[1].strip()
            if not os.path.isabs(resolved):
                resolved = os.path.normpath(os.path.join(base_dir, resolved))
            if os.path.isdir(resolved):
                return resolved
    return ""


def read_build_info(base_dir: str) -> dict[str, str]:
    """Lê ``.build_info.json`` (gerado no build da imagem); vazio se ausente."""
    path = os.path.join(base_dir, ".build_info.json")
    try:
        with open(path, encoding="utf-8") as build_file:
            data = json.load(build_file)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(key): str(value) for key, value in data.items()}


def read_app_version(base_dir: str) -> str:
    """Versão do app: arquivo VERSION, depois .build_info.json, depois fallback."""
    try:
        with open(os.path.join(base_dir, "VERSION"), encoding="utf-8") as version_file:
            version = version_file.read().strip()
            if version:
                return version
    except OSError:
        pass
    return read_build_info(base_dir).get("version") or FALLBACK_APP_VERSION


def _read_head(git_dir: str) -> str:
    try:
        with open(os.path.join(git_dir, "HEAD"), encoding="utf-8") as head_file:
            return head_file.read().strip()
    except OSError:
        return ""


def _common_git_dir(git_dir: str) -> str:
    """Em worktrees, as refs ficam no diretório comum (arquivo ``commondir``)."""
    commondir_path = os.path.join(git_dir, "commondir")
    try:
        with open(commondir_path, encoding="utf-8") as commondir_file:
            rel = commondir_file.read().strip()
    except OSError:
        return git_dir
    if not rel:
        return git_dir
    if not os.path.isabs(rel):
        rel = os.path.normpath(os.path.join(git_dir, rel))
    return rel


def _resolve_commit_from_ref(git_dir: str, ref_name: str) -> str:
    candidates = [git_dir, _common_git_dir(git_dir)]
    seen: set[str] = set()
    for base in candidates:
        if base in seen:
            continue
        seen.add(base)
        ref_path = os.path.join(base, *ref_name.split("/"))
        try:
            with open(ref_path, encoding="utf-8") as ref_file:
                return ref_file.read().strip()[:7]
        except OSError:
            packed_refs = os.path.join(base, "packed-refs")
            try:
                with open(packed_refs, encoding="utf-8") as refs_file:
                    for raw_line in refs_file:
                        line = raw_line.strip()
                        if not line or line.startswith("#") or " " not in line:
                            continue
                        commit, name = line.split(" ", 1)
                        if name == ref_name:
                            return commit[:7]
            except OSError:
                continue
    return ""


def read_git_commit_short(base_dir: str) -> str:
    """Commit curto (7) do checkout; no build empacotado, vem do .build_info.json."""
    git_dir = _git_dir(base_dir)
    if git_dir:
        head = _read_head(git_dir)
        if head and not head.startswith("ref:"):
            return head[:7]
        if head.startswith("ref:"):
            ref_name = head.split(" ", 1)[1].strip()
            commit = _resolve_commit_from_ref(git_dir, ref_name)
            if commit:
                return commit
    return read_build_info(base_dir).get("commit", "")[:7]


def read_git_branch(base_dir: str) -> str:
    """Branch atual do checkout ('detached' em HEAD destacado); build usa .build_info."""
    git_dir = _git_dir(base_dir)
    if git_dir:
        head = _read_head(git_dir)
        if head.startswith("ref: refs/heads/"):
            return head[len("ref: refs/heads/"):]
        if head:
            return "detached"
    return read_build_info(base_dir).get("branch", "")


def read_git_worktree_state(base_dir: str) -> str:
    """clean/dirty/unknown via git status; 'packaged' quando não há .git."""
    if not _git_dir(base_dir):
        return "packaged"
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=normal"],
            cwd=base_dir,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if result.returncode != 0:
            return "unknown"
        return "dirty" if result.stdout.strip() else "clean"
    except (OSError, subprocess.SubprocessError):
        return "unknown"
