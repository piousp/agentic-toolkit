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
