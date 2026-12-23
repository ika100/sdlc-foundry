"""#1445: a fresh web-nextjs repo makes test timing races unlikely by default.

The root layout sets a hydration marker in an effect, the e2e helper waits for it before any input, the example
smoke and e2e tests open pages through that helper, and the example unit test asserts the effect-set marker with an
async query."""
import re

import pytest

import newsvc


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    root = tmp_path_factory.mktemp("web")
    newsvc.main(["race-web", "desc", "--type", "website", "--no-github", "--system", "acme/x-gitops", "--skip-tasks", "--dir", str(root), "--org", "acme"])
    return root / "race-web"


def test_root_layout_renders_the_client_hydration_marker(repo):
    layout = (repo / "app/layout.tsx").read_text()
    assert re.search(r'import \{ HydrationMarker \} from "\./_components/hydration-marker"', layout)
    assert "<HydrationMarker />" in layout
    marker = (repo / "app/_components/hydration-marker.tsx").read_text()
    assert marker.lstrip().startswith('"use client"')
    effect = re.search(r"useEffect\(\(\) => \{(.*?)\}, \[\]\)", marker, re.S)
    assert effect and "document.documentElement.dataset.hydrated" in effect.group(1)


def test_e2e_helper_waits_for_the_marker_after_navigating(repo):
    helper = (repo / "e2e/hydration.ts").read_text()
    body = helper[helper.index("export async function gotoHydrated"):]
    goto, wait = body.find("page.goto("), body.find('toHaveAttribute("data-hydrated"')
    assert 0 <= goto < wait


@pytest.mark.parametrize("spec", ["smoke.spec.ts", "home.spec.ts"])
def test_example_specs_that_open_a_page_use_the_helper(repo, spec):
    text = (repo / "e2e" / spec).read_text()
    assert 'import { gotoHydrated } from "./hydration";' in text
    assert "gotoHydrated(page" in text


def test_smoke_example_never_navigates_without_waiting_for_hydration(repo):
    assert "page.goto(" not in (repo / "e2e/smoke.spec.ts").read_text()


def test_example_unit_test_asserts_the_marker_asynchronously(repo):
    text = (repo / "tests/layout.test.tsx").read_text()
    block = text[text.index('describe("HydrationMarker"'):]
    block = block[:block.index("\n});")]
    assert "render(<HydrationMarker />)" in block
    assert re.search(r'await waitFor\(\(\) => expect\(document\.documentElement\)\.toHaveAttribute\("data-hydrated"', block)
