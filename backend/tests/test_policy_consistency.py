from app.services.policy import search_return_policy
from app.services.policy_documents import load_policy_document


def test_policy_text_matches_partial_refunds_inclusive_window_and_cumulative_review():
    general = search_return_policy("general")

    assert general["return_window_days"] == 7
    assert "final day" in load_policy_document().text
    assert "Partial refunds are allowed" in general["text"]
    assert "cumulative refunds" in general["text"]


def test_damaged_grocery_policy_does_not_promise_refunds_rejected_by_backend():
    grocery = search_return_policy("grocery")

    assert grocery["refundable"] is False
    assert "Reporting damage does not guarantee a refund" in grocery["text"]
