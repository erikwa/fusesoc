# Copyright FuseSoC contributors
# Licensed under the 2-Clause BSD License, see LICENSE for details.
# SPDX-License-Identifier: BSD-2-Clause

import hashlib
import json
import logging
import os
import shutil
import stat
import tempfile
from abc import ABC, abstractmethod
from importlib import import_module

from fusesoc.library import Library
from fusesoc.utils import Launcher

logger = logging.getLogger(__name__)


def get_provider(name):
    return getattr(import_module(f"fusesoc.provider.{name}"), name.capitalize())


def cache_key(config, core_root):
    """Hash everything that decides what a fetch puts in the cache."""
    source = {k: v for k, v in config.items() if k != "cachable"}
    h = hashlib.sha256(json.dumps(source, sort_keys=True).encode())
    for patch in config.get("patches", []):
        patch_file = os.path.join(core_root, patch)
        if os.path.isfile(patch_file):
            with open(patch_file, "rb") as f:
                h.update(hashlib.sha256(f.read()).digest())
    return h.hexdigest()


class Provider(ABC):
    def __init__(self, config, core_root, files_root):
        self.config = config
        self.core_root = core_root
        self.files_root = files_root
        self.cachable = config.get("cachable", "") is not False
        self.patches = config.get("patches", [])

    @abstractmethod
    def _checkout(self, local_dir):
        pass

    def clean_cache(self):
        def _make_tree_writable(topdir):
            # Ensure all files and directories under topdir are writable
            # (and readable) by owner.
            for d, _, files in os.walk(topdir):
                os.chmod(d, os.stat(d).st_mode | stat.S_IWRITE | stat.S_IREAD)
                for fname in files:
                    fpath = os.path.join(d, fname)
                    if os.path.isfile(fpath):
                        os.chmod(
                            fpath, os.stat(fpath).st_mode | stat.S_IWRITE | stat.S_IREAD
                        )

        if os.path.exists(self.files_root):
            _make_tree_writable(self.files_root)
            shutil.rmtree(self.files_root)

    def fetch(self):
        status = self.status()
        if status == "downloaded":
            return
        if status == "outofdate":
            self.clean_cache()
        cache_root = os.path.dirname(self.files_root)
        os.makedirs(cache_root, exist_ok=True)
        # An existing files_root counts as downloaded, so it must only appear
        # once it is complete, also to builds running in parallel
        with tempfile.TemporaryDirectory(prefix=".fetch-", dir=cache_root) as tmp:
            local_dir = os.path.join(tmp, "files")
            self._checkout(local_dir)
            self._patch(local_dir)
            # The local provider does not check anything out
            if os.path.isdir(local_dir):
                try:
                    os.rename(local_dir, self.files_root)
                except OSError:
                    # Use the copy of a parallel build that got there first
                    if not os.path.isdir(self.files_root):
                        raise

    def _patch(self, local_dir):
        for f in self.patches:
            patch_file = os.path.abspath(os.path.join(self.core_root, f))
            if os.path.isfile(patch_file):
                logger.debug(
                    "  applying patch file: "
                    + patch_file
                    + "\n"
                    + "                   to: "
                    + local_dir
                )
                try:
                    Launcher("git", ["apply", patch_file], local_dir).run()
                except OSError:
                    raise RuntimeError("Failed to call 'git' for patching core")

    def status(self):
        if not self.cachable:
            return "outofdate"
        if not os.path.isdir(self.files_root):
            return "empty"
        else:
            return "downloaded"

    @staticmethod
    def init_library(library: Library) -> None:
        """Initialize FuseSoC library.

        .. note::

           Method required by the FuseSoC library manager.

        Args:
            library: The FuseSoC library object.
        """
        raise NotImplementedError(
            "The 'init_library' static method required by the FuseSoC library manager is not implemented by this provider"
        )

    @staticmethod
    def update_library(library: Library) -> None:
        """Update FuseSoC library.

        .. note::

           Method required by the FuseSoC library manager.

        Args:
            library: The FuseSoC library object.
        """
        raise NotImplementedError(
            "The 'update_library' static method required by the FuseSoC library manager is not implemented by this provider"
        )
