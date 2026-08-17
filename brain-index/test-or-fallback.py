"""One runnable check for the AND->OR fallback helper (ponytail: lazy code needs its check).

Pure-function test, no DB, no subprocess -- mirrors test-classify-rules.py's
importlib-load pattern.
"""
import importlib.util
import pathlib

spec = importlib.util.spec_from_file_location(
    "brain", pathlib.Path(__file__).parent / "brain.py"
)
brain = importlib.util.module_from_spec(spec)
spec.loader.exec_module(brain)


def test_or_fallback_relaxes_and_to_or():
    and_match = brain.sanitize_query("close skill lite tier")
    or_match = brain.or_fallback_query(and_match)
    assert or_match.count(" OR ") == 3, f"expected 3 ORs for 4 tokens, got: {or_match!r}"
    assert '"close"' in or_match and '"tier"' in or_match, f"tokens lost: {or_match!r}"


def test_or_fallback_single_token_has_no_or():
    and_match = brain.sanitize_query("solo")
    or_match = brain.or_fallback_query(and_match)
    assert " OR " not in or_match, f"single token should have no OR: {or_match!r}"
    assert or_match == and_match


if __name__ == "__main__":
    test_or_fallback_relaxes_and_to_or()
    test_or_fallback_single_token_has_no_or()
    print("PASS")
