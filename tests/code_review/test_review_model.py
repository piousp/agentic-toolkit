"""Cases for the comment model of skills/coding/pablo-code-review/scripts/review_model.py."""

import json


def test_related_path_joins_paths_whose_stems_end_alike_at_a_word_boundary_and_the_same_extension(cr_scripts):
    """pablo-code-review comments: related_path joins paths whose stems end alike at a word boundary and the same extension"""
    from review_model import related_path

    pairs = [
        ("RequestContext.scala", "ReaderRequestContext.scala"),
        ("src/order.ts", "src/order.ts"),
        ("a/order.ts", "b/order.ts"),
        ("order.ts", "sortOrder.ts"),
        ("request_context.py", "reader_request_context.py"),
        ("test.py", "latest.py"),
        ("RequestContext.ts", "ReaderRequestContext.scala"),
    ]
    got = [related_path(a, b) for a, b in pairs]

    assert got == [True, True, True, True, True, False, False], f"got {got}"


def test_an_inline_comment_on_a_related_path_is_a_candidate_at_any_line(cr_scripts):
    """pablo-code-review comments: an inline comment on a related path is a candidate at any line"""
    from review_model import candidates

    doc = {"id": 501, "kind": "inline", "path": "src/main/scala/RequestContext.scala", "line": 20, "original_line": 20}
    items = [
        {
            "id": "X1",
            "severity": "HIGH",
            "locations": [{"path": "src/main/scala/reader/ReaderRequestContext.scala", "start": 40, "end": 44}],
        }
    ]
    got = json.dumps(candidates([doc], items))

    assert got == '{"X1": [501]}', f"got {got}"


def test_review_and_issue_comments_are_candidates_of_every_item_except_fyi(cr_scripts):
    """pablo-code-review comments: review and issue comments are candidates of every item except FYI"""
    from review_model import candidates

    comments = [
        {"id": 8001, "kind": "review", "path": None, "line": None, "original_line": None},
        {"id": 7001, "kind": "issue", "path": None, "line": None, "original_line": None},
    ]
    items = [
        {"id": "G2", "severity": "GAP", "locations": []},
        {"id": "F1", "severity": "FYI", "locations": []},
    ]
    got = json.dumps(candidates(comments, items))

    assert got == '{"G2": [7001, 8001]}', f"got {got}"


def test_a_candidate_entry_carries_id_author_path_line_and_a_one_line_excerpt_of_at_most_120_characters(cr_scripts):
    """pablo-code-review comments: a candidate entry carries id, author, path, line and a one-line excerpt of at most 120 characters"""
    from review_model import candidate_entries

    def comment(identifier, body, line, original):
        return {
            "id": identifier,
            "kind": "inline",
            "author": "asmith",
            "path": "src/pay.ts",
            "line": line,
            "original_line": original,
            "body": body,
        }

    doc = {
        "status": "checked",
        "candidates": {"B1": [9005, 9004, 9006, 9007]},
        "comments": [
            comment(9004, "Is the retry bounded?", None, 31),
            comment(9005, "x" * 120, 5, 5),
            comment(9006, "a\n" * 60 + "b", 6, 6),
            {
                "id": 9007,
                "kind": "review",
                "author": None,
                "path": None,
                "line": None,
                "original_line": None,
                "body": "Short   body\n here",
            },
        ],
    }
    entries = candidate_entries(doc, "B1")
    got = (
        f"{json.dumps(entries[0])} {len(entries[1]['excerpt'])} {len(entries[2]['excerpt'])} "
        f"{entries[2]['excerpt'].endswith('...')} {chr(10) in entries[2]['excerpt']} {json.dumps(entries[3])}"
    )
    want = (
        '{"id": 9004, "author": "asmith", "path": "src/pay.ts", "line": 31, "excerpt": "Is the retry bounded?"} '
        '120 120 True False {"id": 9007, "author": null, "path": null, "line": null, "excerpt": "Short body here"}'
    )

    assert got == want, f"got {got!r}, want {want!r}"


def test_with_candidates_fills_only_the_candidates_and_not_checked_empties_them(cr_scripts):
    """pablo-code-review comments: with_candidates fills only the candidates and not_checked empties them"""
    from review_model import candidate_ids, with_candidates

    checked = {"status": "checked", "candidates": {"H2": [9001], "L1": [9001, 9002]}, "comments": []}
    tpl = {
        "schema": "s",
        "items": {
            "H2": {"explanation": "e", "candidates": []},
            "L1": {"candidates": [5]},
            "N1": {"candidates": []},
        },
        "prior": [],
    }
    before = json.dumps(tpl)
    out = with_candidates(tpl, checked)
    unchecked = with_candidates(tpl, {"status": "not_checked", "candidates": {}, "comments": []})
    got = (
        f"{json.dumps(out['items'])} {out['schema']} {json.dumps(tpl) == before} "
        f"{json.dumps(unchecked['items'])} "
        f"{candidate_ids({'status': 'not_checked', 'candidates': {'H2': [1]}}, 'H2')} "
        f"{candidate_ids(checked, 'zz')}"
    )
    want = (
        '{"H2": {"explanation": "e", "candidates": [9001]}, "L1": {"candidates": [9001, 9002]}, "N1": {"candidates": []}} '
        "s True "
        '{"H2": {"explanation": "e", "candidates": []}, "L1": {"candidates": []}, "N1": {"candidates": []}} '
        "[] []"
    )

    assert got == want, f"got {got!r}, want {want!r}"
