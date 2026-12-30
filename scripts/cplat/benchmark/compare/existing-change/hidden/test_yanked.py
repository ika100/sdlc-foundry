"""Graded tests of `existing-change`: the metadata of a wheel, offered without the wheel (PEP 658, PEP 714).

The file keeps the name the task was planned with. The planned change, yanked files, is in the upstream project since
2026-12-30, so this one replaced it.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import zipfile

import pytest

ATTRS = ("data-core-metadata", "data-dist-info-metadata")
DEMO = "demo-1.0-py3-none-any.whl"


def metadata(name: str, version: str = "1.0", note: str = "") -> bytes:
    """A METADATA file with non-ASCII text and mixed line ends, so that any re-encoding shows."""
    return f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\nSummary: gr\u00fc\u00dfe {note}\r\n\nbody\n\n".encode()


def wheel(*entries: tuple[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in entries:
            z.writestr(name, content)
    return out.getvalue()


def simple_wheel(dist: str, content: bytes, version: str = "1.0") -> bytes:
    return wheel((f"{dist}/__init__.py", b""), (f"{dist}-{version}.dist-info/WHEEL", b"Wheel-Version: 1.0\n"),
                 (f"{dist}-{version}.dist-info/METADATA", content))


def digest(algorithm: str, content: bytes) -> str:
    return f"{algorithm}={hashlib.new(algorithm, content).hexdigest()}"


def announced(link) -> list[str | None]:
    return [link.attrs.get(a) for a in ATTRS]


def assert_not_offered(server, page: str, filename: str) -> None:
    link = server.links(page)[filename]
    assert not set(ATTRS) & set(link.attrs), link.attrs
    assert server.get(f"/packages/{filename}.metadata").status == 404


# ---- the metadata file --------------------------------------------------------------------------------------------------

def test_the_metadata_of_a_wheel_is_served_byte_for_byte(serve, packages):
    content = metadata("demo")
    (packages / DEMO).write_bytes(simple_wheel("demo", content))
    answer = serve().get(f"/packages/{DEMO}.metadata")
    assert (answer.status, answer.body) == (200, content)


def test_a_wheel_in_a_sub_folder_has_its_metadata_beside_its_own_address(serve, packages):
    content = metadata("demo")
    (packages / "team" / "a").mkdir(parents=True)
    (packages / "team" / "a" / DEMO).write_bytes(simple_wheel("demo", content))
    server = serve()
    link = server.links("/simple/demo/")[DEMO]
    address = link.href.split("#")[0]
    assert address.endswith(f"/packages/team/a/{DEMO}")
    answer = server.get(address + ".metadata")
    assert (answer.status, answer.body) == (200, content)
    assert server.get(f"/packages/{DEMO}.metadata").status == 404


def test_a_wheel_in_the_second_package_directory_is_offered_too(serve, packages, tmp_path):
    content = metadata("demo")
    second = tmp_path / "second"
    second.mkdir()
    (second / DEMO).write_bytes(simple_wheel("demo", content))
    server = serve("--hash-algo", "sha256", roots=[packages, second])
    assert announced(server.links("/simple/demo/")[DEMO]) == [digest("sha256", content)] * 2
    assert server.get(f"/packages/{DEMO}.metadata").body == content


# ---- the link -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("algorithm", ["sha256", "sha512", "md5"])
def test_the_link_announces_the_digest_with_the_configured_algorithm(serve, packages, algorithm):
    content = metadata("demo")
    data = simple_wheel("demo", content)
    (packages / DEMO).write_bytes(data)
    link = serve("--hash-algo", algorithm).links("/simple/demo/")[DEMO]
    assert announced(link) == [digest(algorithm, content)] * 2
    assert link.href.endswith(f"/packages/{DEMO}#{digest(algorithm, data)}")


def test_without_an_option_the_digest_uses_the_algorithm_of_the_links_fragment(serve, packages):
    content = metadata("demo")
    (packages / DEMO).write_bytes(simple_wheel("demo", content))
    link = serve().links("/simple/demo/")[DEMO]
    algorithm = link.href.split("#")[1].split("=")[0]
    assert announced(link) == [digest(algorithm, content)] * 2


def test_without_hashing_the_link_says_true(serve, packages):
    content = metadata("demo")
    (packages / DEMO).write_bytes(simple_wheel("demo", content))
    server = serve("--hash-algo", "off")
    link = server.links("/simple/demo/")[DEMO]
    assert announced(link) == ["true", "true"]
    assert "#" not in link.href
    assert server.get(f"/packages/{DEMO}.metadata").body == content


# ---- the wheel's own directory ------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("filename", "directory"), [
    ("My_Pkg-1.0-py3-none-any.whl", "my_pkg-1.0.dist-info"),
    ("my_pkg-1.0-py3-none-any.whl", "My.Pkg-1.0.dist-info"),
    ("my.pkg-1.0-py3-none-any.whl", "my_pkg-1.0.dist-info"),
])
def test_the_directory_is_found_however_the_name_is_spelled(serve, packages, filename, directory):
    content = metadata("my-pkg")
    (packages / filename).write_bytes(wheel(("my_pkg/__init__.py", b""), (f"{directory}/METADATA", content)))
    server = serve("--hash-algo", "sha256")
    assert announced(server.links("/simple/my-pkg/")[filename]) == [digest("sha256", content)] * 2
    assert server.get(f"/packages/{filename}.metadata").body == content


def test_a_wheel_with_a_build_number_is_offered(serve, packages):
    content = metadata("demo")
    filename = "demo-1.0-2-py3-none-any.whl"
    (packages / filename).write_bytes(simple_wheel("demo", content))
    server = serve("--hash-algo", "sha256")
    assert announced(server.links("/simple/demo/")[filename]) == [digest("sha256", content)] * 2
    assert server.get(f"/packages/{filename}.metadata").body == content


def test_the_metadata_of_other_projects_in_the_wheel_is_ignored(serve, packages):
    content = metadata("demo")
    (packages / DEMO).write_bytes(wheel(
        ("another-3.0.dist-info/METADATA", metadata("another", "3.0")),
        ("demo/_vendor/demo-1.0.dist-info/METADATA", metadata("demo", note="vendored")),
        ("demo-1.0.dist-info/METADATA", content),
        ("zeta-3.0.dist-info/METADATA", metadata("zeta", "3.0"))))
    server = serve("--hash-algo", "sha256")
    assert server.get(f"/packages/{DEMO}.metadata").body == content
    assert announced(server.links("/simple/demo/")[DEMO]) == [digest("sha256", content)] * 2


def test_a_wheel_with_only_the_metadata_of_other_projects_offers_none(serve, packages):
    (packages / DEMO).write_bytes(wheel(
        ("another-3.0.dist-info/METADATA", metadata("another", "3.0")),
        ("demo/_vendor/demo-1.0.dist-info/METADATA", metadata("demo", note="vendored"))))
    (packages / "good-1.0-py3-none-any.whl").write_bytes(simple_wheel("good", metadata("good")))
    server = serve()
    assert_not_offered(server, "/simple/demo/", DEMO)
    assert server.get("/packages/good-1.0-py3-none-any.whl.metadata").status == 200


# ---- files without metadata ---------------------------------------------------------------------------------------------

def damaged_wheel() -> bytes:
    """A zip archive whose directory is intact, but whose METADATA entry fails its checksum."""
    content = b"Metadata-Version: 2.1\nName: demo\nVersion: 1.3\n"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("demo-1.3.dist-info/METADATA", content)
    data = out.getvalue()
    assert data.count(content) == 1
    return data.replace(content, content.replace(b"Version: 1.3", b"Version: 9.9"))


def test_files_without_readable_metadata_keep_their_links_and_offer_none(serve, packages):
    good = metadata("demo")
    (packages / DEMO).write_bytes(simple_wheel("demo", good))
    others = {
        "demo-1.0.tar.gz": b"no archive at all",
        "demo-1.0.zip": wheel(("demo-1.0.dist-info/METADATA", good)),
        "demo-1.0-py3.8.egg": wheel(("EGG-INFO/PKG-INFO", good), ("demo-1.0.dist-info/METADATA", good)),
        "demo-1.1-py3-none-any.whl": wheel(("demo/__init__.py", b""), ("demo-1.1.dist-info/WHEEL", b"")),
        "demo-1.2-py3-none-any.whl": b"this is not a zip archive",
        "demo-1.3-py3-none-any.whl": damaged_wheel(),
        "demo-1.4-py3-none-any.whl": b"",
    }
    for filename, data in others.items():
        (packages / filename).write_bytes(data)
    server = serve("--hash-algo", "sha256")
    links = server.links("/simple/demo/")
    assert set(links) == {DEMO, *others}
    assert announced(links[DEMO]) == [digest("sha256", good)] * 2
    for filename, data in others.items():
        assert links[filename].href.endswith(f"/packages/{filename}#{digest('sha256', data)}")
        assert_not_offered(server, "/simple/demo/", filename)


def test_the_metadata_of_a_wheel_that_does_not_exist_is_not_found(serve, packages):
    (packages / DEMO).write_bytes(simple_wheel("demo", metadata("demo")))
    server = serve()
    assert server.get(f"/packages/{DEMO}.metadata").status == 200
    assert server.get("/packages/demo-2.0-py3-none-any.whl.metadata").status == 404
    assert server.get(f"/packages/{DEMO}.metadata.metadata").status == 404


# ---- access and caching -------------------------------------------------------------------------------------------------

def test_the_metadata_has_the_access_rules_of_a_download(serve, packages, tmp_path):
    content = metadata("demo")
    (packages / DEMO).write_bytes(simple_wheel("demo", content))
    users = tmp_path / "users"
    users.write_text("ann:{SHA}" + base64.b64encode(hashlib.sha1(b"secret").digest()).decode() + "\n")
    server = serve("-P", str(users), "-a", "download")
    for path in (f"/packages/{DEMO}", f"/packages/{DEMO}.metadata"):
        assert server.get(path).status == 401, path
        assert server.get(path, user="ann:wrong").status == 403, path
        assert server.get(path, user="ann:secret").status == 200, path
    assert server.get(f"/packages/{DEMO}.metadata", user="ann:secret").body == content
    assert None not in announced(server.links("/simple/demo/")[DEMO])


def test_the_metadata_has_the_caching_header_of_a_download(serve, packages):
    (packages / DEMO).write_bytes(simple_wheel("demo", metadata("demo")))
    server = serve("--cache-control", "1900")
    wheel_answer, answer = server.get(f"/packages/{DEMO}"), server.get(f"/packages/{DEMO}.metadata")
    assert answer.status == 200
    assert answer.headers["cache-control"] == wheel_answer.headers["cache-control"] == "public, max-age=1900"


def test_without_a_cache_lifetime_the_metadata_has_no_caching_header(serve, packages):
    (packages / DEMO).write_bytes(simple_wheel("demo", metadata("demo")))
    answer = serve().get(f"/packages/{DEMO}.metadata")
    assert answer.status == 200 and "cache-control" not in answer.headers


# ---- changes while the server runs --------------------------------------------------------------------------------------

def test_uploading_replacing_and_removing_a_wheel_changes_both_answers(serve):
    server = serve("--overwrite", "--hash-algo", "sha256")
    first, second = metadata("demo", note="first"), metadata("demo", note="second, and longer")
    for content in (first, second):
        assert server.post({":action": "file_upload"}, (DEMO, simple_wheel("demo", content))).status == 200
        assert announced(server.links("/simple/demo/")[DEMO]) == [digest("sha256", content)] * 2
        assert server.get(f"/packages/{DEMO}.metadata").body == content
    assert server.post({":action": "remove_pkg", "name": "demo", "version": "1.0"}).status == 200
    assert server.get(f"/packages/{DEMO}.metadata").status == 404
    assert server.get("/simple/demo/").status == 404


# ---- everything else stays ----------------------------------------------------------------------------------------------

def test_the_other_pages_and_downloads_stay_as_they_are(serve, packages):
    data = simple_wheel("demo", metadata("demo"))
    (packages / DEMO).write_bytes(data)
    (packages / "other_pkg-2.0.tar.gz").write_bytes(b"archive")
    server = serve("--hash-algo", "sha256")
    assert server.get(f"/packages/{DEMO}.metadata").status == 200
    assert "serving 2 packages" in server.get("/").text
    assert {text: link.attrs for text, link in server.links("/simple/").items()} == {
        "demo": {"href": "demo/"}, "other-pkg": {"href": "other-pkg/"}}
    listed = server.links("/packages/")
    assert {text: link.attrs for text, link in listed.items()} == {
        DEMO: {"href": f"/packages/{DEMO}#{digest('sha256', data)}"},
        "other_pkg-2.0.tar.gz": {"href": f"/packages/other_pkg-2.0.tar.gz#{digest('sha256', b'archive')}"}}
    page = json.loads(server.get("/demo/json").text)
    assert page["info"] == {"version": "1.0"}
    assert [r["url"] for r in page["releases"]["1.0"]] == [f"{server.base}packages/{DEMO}"]
    assert server.get(f"/packages/{DEMO}").body == data
