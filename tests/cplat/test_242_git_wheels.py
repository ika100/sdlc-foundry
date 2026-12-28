"""Spec 242, AC-242.3: a private library is read through git over https, the form the library template documents for
private repos; github.com refuses tokens on a private repo's releases/download URL, so the git form must count as a wheel
source for the App's `wheels` token, the installation selection and the doctor."""
from __future__ import annotations

import doctor_packages


def test_the_git_form_and_the_release_asset_form_both_name_their_repo():  # AC-242.3
    text = "\n".join([
        'dependencies = [',
        '  "a @ git+https://github.com/acme/lib-a@v1.2.0",',
        '  "b @ git+https://github.com/acme/lib.b.git@v2",',
        '  "c @ https://github.com/acme/lib-c/releases/download/v1/lib_c-1-py3-none-any.whl",',
        '  "d @ git+https://github.com/acme/lib-d.git#egg=d",',
        '  "e @ git+https://github.com/acme/lib-e",',
        ']',
    ])
    assert doctor_packages.wheel_sources(text) == [
        ("acme", "lib-a"), ("acme", "lib.b"), ("acme", "lib-c"), ("acme", "lib-d"), ("acme", "lib-e")]


def test_a_plain_repo_link_is_no_wheel_source():  # AC-242.3
    assert doctor_packages.wheel_sources('[project.urls]\nHomepage = "https://github.com/acme/lib"\n') == []


def test_a_repo_with_only_a_git_dependency_of_its_owner_is_wheels_only(tmp_path):  # AC-242.3
    (tmp_path / "pyproject.toml").write_text('dependencies = ["lib @ git+https://github.com/acme/lib@v1.0.0"]\n')
    assert doctor_packages.wheels_only(tmp_path, "acme")
    assert not doctor_packages.wheels_only(tmp_path, "other")
