'''Which code made a result: the commit counts only in a checkout of the add-on.'''
import subprocess

import pytest

from mardmo_llm import version


def git(path, *args):
    subprocess.run(['git', '-C', str(path), *args], check=True, capture_output=True)


@pytest.fixture
def checkout(tmp_path):
    '''A repository with one commit, in which the package lies.'''
    git(tmp_path, 'init', '-q')
    git(tmp_path, '-c', 'user.name=t', '-c', 'user.email=t@example.org', 'commit', '-q', '--allow-empty', '-m', 'x')
    return tmp_path


def test_a_clean_checkout(checkout, monkeypatch):
    monkeypatch.setattr(version, 'ROOT', checkout.resolve())
    sha, modified = version.commit()
    assert len(sha) == 40 and modified is False
    (checkout / 'new.py').write_text('x = 1\n')
    assert version.commit() == (sha, True)


def test_an_installed_copy_inside_another_repository(checkout, monkeypatch):
    site_packages = checkout / 'env' / 'site-packages'
    site_packages.mkdir(parents=True)
    monkeypatch.setattr(version, 'ROOT', site_packages.resolve())
    assert version.commit() == (None, None)


def test_without_git(tmp_path, monkeypatch):
    monkeypatch.setattr(version, 'ROOT', tmp_path.resolve())
    monkeypatch.setenv('PATH', '')
    assert version.commit() == (None, None)


def test_the_fingerprint_ignores_key_order():
    assert version.fingerprint({'a': 1, 'b': 2}) == version.fingerprint({'b': 2, 'a': 1})
    assert version.fingerprint({'a': 1}) != version.fingerprint({'a': 2})
