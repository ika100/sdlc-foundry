"""Spec 275, t5: `needs.render` lists the questions of a spec need; other items render as before."""
import needs


def doc(items):
    return {"items": items, "unavailable": []}


def item(**kw):
    return {"kind": "escalation", "stage": "Build", "reason": "r", "command": "c", **kw}


def test_render_lists_one_question_line_per_file_and_marks_answered():
    out = needs.render(doc([item(questions=[
        {"key": "tests/a.py", "reason": "assertion lines changed"},
        {"key": "tests/b.py", "reason": "ids changed", "answered": True}])])).splitlines()
    assert out[1] == "  question tests/a.py: assertion lines changed"
    assert out[2] == "  question tests/b.py: ids changed (answered)"
    assert out[3] == "1 item need you"


def test_render_of_an_item_without_questions_is_unchanged():
    assert needs.render(doc([item(), item(questions=[])])).splitlines()[-1] == "2 items need you"
    assert len(needs.render(doc([item()])).splitlines()) == 2


def test_render_falls_back_to_the_question_text():
    out = needs.render(doc([item(questions=[{"key": "tests/a.py", "text": "Apply it?"}])])).splitlines()
    assert out[1] == "  question tests/a.py: Apply it?"
