#!/usr/bin/env python3
#
# (C) Pywikibot team, 2026
#
# Distributed under the terms of the MIT license.
#
"""Test cases for the :mod:`config` module."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from contextlib import suppress
from pathlib import Path, PurePosixPath, PureWindowsPath
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from pywikibot import config
from pywikibot.family import Family
from tests.aspects import TestCase


class ConfigPathTestCase(TestCase):

    """Test configuration path helpers."""

    net = False

    def test_register_families_zip(self) -> None:
        """Discover and load archived families without duplicate paths."""
        with (
            TemporaryDirectory() as tmp,
            patch.dict(config.family_files, {}, clear=True),
            patch.dict(Family._families, {}, clear=True),
            patch.dict(sys.modules),
            patch.object(sys, 'path', sys.path.copy())
        ):
            archive = Path(tmp) / 'families.zip'
            folder = archive / 'families'
            expected = {}
            with ZipFile(archive, 'w') as zip_file:
                for name in ('zipalpha', 'zipbeta'):
                    filename = name + '_family.py'
                    zip_file.writestr(
                        'families/' + filename,
                        'from pywikibot.family import Family as BaseFamily\n'
                        'class Family(BaseFamily):\n'
                        f'    name = {name!r}\n'
                        "    langs = {'en': 'example.invalid'}\n")
                    expected[name] = str(folder / filename)
                zip_file.writestr('other/unused_family.py', '')

            config.register_families_folder(folder, not_exists_ok=True)
            self.assertEqual(config.family_files, expected)
            for name in expected:
                self.assertEqual(Family.load(name).name, name)
            self.assertEqual(sys.path.count(str(folder)), 1)

            config.register_families_folder(archive)
            expected['unused'] = str(archive / 'other/unused_family.py')
            self.assertEqual(config.family_files, expected)

    def test_register_families_missing_folder(self) -> None:
        """Retain missing-folder and non-directory error handling."""
        with (
            TemporaryDirectory() as tmp,
            patch.dict(config.family_files, {}, clear=True)
        ):
            archive = Path(tmp) / 'families.zip'
            with ZipFile(archive, 'w') as zip_file:
                zip_file.writestr('families/example_family.py', '')
            for folder in (Path(tmp) / 'missing', archive / 'missing'):
                with self.subTest(folder=folder):
                    msg = r'Family folder .* does not exist'
                    with self.assertRaisesRegex(FileNotFoundError, msg):
                        config.register_families_folder(folder)
                    config.register_families_folder(folder,
                                                    not_exists_ok=True)
            file_path = Path(tmp) / 'plain.txt'
            file_path.touch()
            with self.assertRaisesRegex(NotADirectoryError,
                                        'Not a directory'):
                config.register_families_folder(file_path)
            self.assertEqual(config.family_files, {})

    def test_shortpath_path_containment(self) -> None:
        """Test shortpath uses path components for containment."""
        base_dir = Path.cwd() / 'pywikibot'
        child = base_dir / 'data' / 'file.txt'
        sibling = base_dir.with_name(base_dir.name + '-extra') / 'file.txt'

        with patch.object(config, 'base_dir', str(base_dir)):
            self.assertEqual(config.shortpath(str(base_dir)), '')
            self.assertEqual(config.shortpath(str(child)),
                             str(Path('data') / 'file.txt'))
            self.assertEqual(config.shortpath(str(sibling)), str(sibling))

    def test_shortpath_path_flavours(self) -> None:
        """Test POSIX, Windows drive, and Windows UNC path handling."""
        cases = (
            (PurePosixPath,
             '/srv/pywikibot',
             '/srv/pywikibot/data/file.txt',
             '/srv/pywikibot-extra/file.txt',
             'data/file.txt'),
            (PureWindowsPath,
             r'C:\Users\bot\pywikibot',
             r'C:\Users\bot\pywikibot\data\file.txt',
             r'C:\Users\bot\pywikibot-extra\file.txt',
             r'data\file.txt'),
            (PureWindowsPath,
             r'\\server\share\pywikibot',
             r'\\server\share\pywikibot\data\file.txt',
             r'\\server\share\pywikibot-extra\file.txt',
             r'data\file.txt'),
        )

        for path_type, base, child, sibling, relative_child in cases:
            with (
                self.subTest(path_type=path_type, base=base),
                patch.object(config, 'Path', path_type),
                patch.object(config, 'base_dir', base)
            ):
                self.assertEqual(config.shortpath(base), '')
                self.assertEqual(config.shortpath(child), relative_child)
                self.assertEqual(config.shortpath(sibling), sibling)

    def test_shortpath_different_windows_drive(self) -> None:
        """Test paths on another Windows drive are not shortened."""
        base = r'C:\Users\bot\pywikibot'
        path = r'D:\pywikibot\file.txt'
        with (
            patch.object(config, 'Path', PureWindowsPath),
            patch.object(config, 'base_dir', base)
        ):
            self.assertEqual(config.shortpath(path), path)


class NoUserConfigTestCase(TestCase):

    """Test loading config without user-config.py."""

    net = False

    def _run_config_import(
        self,
        tmp_dir: str,
        env_overrides: dict[str, str | None],
        extra_args: list[str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Import pywikibot.config in an isolated subprocess."""
        env = os.environ.copy()
        for key in ('PYWIKIBOT_NO_USER_CONFIG', 'PYWIKIBOT_DIR',
                    'PYWIKIBOT_DIR_PWB', 'PYWIKIBOT_USERNAME',
                    'PWB_USERNAME'):
            env.pop(key, None)
        env['HOME'] = tmp_dir
        env['USERPROFILE'] = tmp_dir
        env['PYWIKIBOT_DIR'] = tmp_dir
        env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1])
        for key, value in env_overrides.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value

        code = (
            'import json, pywikibot.config as c; '
            'print(json.dumps({'
            '"family": c.family, '
            '"mylang": c.mylang, '
            '"usernames": {k: dict(v) for k, v in c.usernames.items()}'
            '}))'
        )
        args = [sys.executable, '-c', code, *(extra_args or [])]
        return subprocess.run(
            args,
            cwd=tmp_dir,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_default_without_user_config(self) -> None:
        """Default import succeeds silently with wikipedia:test."""
        with TemporaryDirectory() as tmp:
            proc = self._run_config_import(tmp, {})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(data['family'], 'wikipedia')
        self.assertEqual(data['mylang'], 'test')
        self.assertEqual(data['usernames'], {})
        self.assertNotIn('cannot be loaded', proc.stderr)
        self.assertNotIn('family and mylang are not set', proc.stderr)

    def test_no_user_config_zero_raises(self) -> None:
        """PYWIKIBOT_NO_USER_CONFIG=0 raises RuntimeError when missing."""
        with TemporaryDirectory() as tmp:
            proc = self._run_config_import(
                tmp, {'PYWIKIBOT_NO_USER_CONFIG': '0'})
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('RuntimeError', proc.stderr)

    def test_no_user_config_one_warns(self) -> None:
        """PYWIKIBOT_NO_USER_CONFIG=1 succeeds and warns when missing."""
        with TemporaryDirectory() as tmp:
            proc = self._run_config_import(
                tmp, {'PYWIKIBOT_NO_USER_CONFIG': '1'})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('cannot be loaded', proc.stdout + proc.stderr)

    def test_custom_config_missing_raises(self) -> None:
        """Explicit missing -config: raises RuntimeError when env unset."""
        with TemporaryDirectory() as tmp:
            proc = self._run_config_import(
                tmp, {}, extra_args=['-config:missing-custom.py'])
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('RuntimeError', proc.stderr)

    def test_env_username_fallback(self) -> None:
        """PYWIKIBOT_USERNAME and PWB_USERNAME act as fallback."""
        for var, name in (('PYWIKIBOT_USERNAME', 'EnvUser'),
                          ('PWB_USERNAME', 'ToolUser')):
            with self.subTest(var=var), TemporaryDirectory() as tmp:
                proc = self._run_config_import(tmp, {var: name})
                self.assertEqual(proc.returncode, 0, proc.stderr)
                data = json.loads(proc.stdout.strip().splitlines()[-1])
                self.assertEqual(data['usernames'], {'*': {'*': name}})

    def test_env_username_does_not_override_config(self) -> None:
        """Explicit usernames in user-config.py take precedence over env."""
        with TemporaryDirectory() as tmp:
            cfg = Path(tmp) / 'user-config.py'
            cfg.write_text(
                "family = 'wikipedia'\n"
                "mylang = 'en'\n"
                "usernames['wikipedia']['en'] = 'ConfigUser'\n",
                encoding='utf-8',
            )
            proc = self._run_config_import(
                tmp, {'PYWIKIBOT_USERNAME': 'EnvUser'})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(data['usernames'],
                         {'wikipedia': {'en': 'ConfigUser'}})


if __name__ == '__main__':
    with suppress(SystemExit):
        unittest.main()
