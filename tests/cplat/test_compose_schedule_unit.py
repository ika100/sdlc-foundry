"""Unit tests for the schedule flags of `cplat component add|set` (spec 258, AC-258.6): the parser and `build_entry`."""
import compose

SHAPE = {"id": "svc-java", "runtime": {"port": 8080, "probes": {"liveness": "/l", "readiness": "/r"}, "user": 65532,
                                        "metrics": {"path": "/m"}, "resources": {}, "volumes": {}, "env": {}}}


def entry_for(*argv):
    ns = compose.build_parser().parse_args(["add", "job", *argv])
    return compose.build_entry("job", "acme/job", SHAPE, None, "ghcr.io/acme", ns, {})


def test_scheduled_entry_has_no_http_keys():  # AC-258.6
    e = entry_for("--schedule", "0 3 * * *")
    assert e["schedule"] == "0 3 * * *" and "command" not in e
    assert not {"port", "probes", "metrics", "expose", "replicas"} & set(e)
    assert e["image"] == "ghcr.io/acme/job" and e["instances"] == {"dev": {}}


def test_command_is_split_like_a_shell_line():  # AC-258.6
    assert entry_for("--schedule", "0 3 * * *", "--command", 'python -m r "a b"')["command"] == ["python", "-m", "r", "a b"]


def test_unscheduled_entry_keeps_its_http_keys():  # AC-258.6
    e = entry_for()
    assert e["port"] == 8080 and "probes" in e and "metrics" in e and "schedule" not in e


def test_parser_knows_suspend_and_resume():  # AC-258.6
    ns = compose.build_parser().parse_args(["set", "job", "--instance", "dev", "--suspend"])
    assert ns.suspend and not ns.resume
