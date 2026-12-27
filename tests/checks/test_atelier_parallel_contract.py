"""Cases for the parallel dispatch contract the pablo-atelier skill publishes."""

from support.agent_docs import para
from support.paths import ROOT

README = ROOT / "skills" / "coding" / "pablo-atelier" / "README.md"


def flat(text):
    """Return the text with its whitespace collapsed to one line."""
    return " ".join(text.split())


def test_the_atelier_readme_publishes_the_declared_path_list_the_agent_slot_and_the_fragment_slot():
    """T6 the atelier README publishes the declared path list, the agent slot and the fragment slot: the schema-4 paragraph carries them."""
    paragraph = flat(para(README.read_text(encoding="utf-8"), "The run manifest is exactly"))
    missing = [
        needle
        for needle in ("declared path", "`agent`", "`fragment`", "code-implementer")
        if needle not in paragraph
    ]
    assert not missing, "T6: the schema-4 paragraph does not carry " + repr(missing)


def test_the_atelier_readme_publishes_the_manifest_equality():
    """T11 the atelier README publishes the manifest equality: the schema-4 paragraph carries the refusal of a manifest that differs from the plan line."""
    paragraph = flat(para(README.read_text(encoding="utf-8"), "The run manifest is exactly"))
    sentence = (
        "refuses with `TICKET_INVALID` a manifest whose `allowedPaths` differ from the declared "
        "paths of the step's plan line"
    )
    missing = [
        needle
        for needle in ("`allowedPaths`", "differ", "`TICKET_INVALID`", sentence)
        if needle not in paragraph
    ]
    assert not missing, "T11: the schema-4 paragraph does not carry " + repr(missing)
