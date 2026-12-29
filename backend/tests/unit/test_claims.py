"""Claim-by-claim check: numbers must appear in the cited passage; wording must mostly match."""

from src.contracts import Evidence
from src.orchestrator.claims import check_claims

CTX = ("[1] annex.pdf p.1\nC.3 Where the Index has moved by more than five per cent (5%), the Contract Price shall be "
       "adjusted by the full movement. The Q3 adjustment equals +18.0%.\n\n---\n\n"
       "[2] report.pdf p.1\nManagement expects margins to recover within two quarters.")
EV = [Evidence(id="ev_1", source_name="annex.pdf", snippet="C.3 Where"), Evidence(id="ev_2", source_name="report.pdf", snippet="")]


def by_status(text):
    return [c["status"] for c in check_claims(text, EV, CTX)]


def test_supported_uses_full_context_not_snippet():
    assert by_status("The Contract Price is adjusted by the full movement when the Index moves more than 5% [1].") == ["supported"]


def test_wrong_number_is_unsupported():
    claims = check_claims("The Q3 adjustment equals 12.5% [1].", EV, CTX)
    assert claims[0]["status"] == "unsupported" and claims[0]["missing"] == ["12.5%"]


def test_number_cited_to_wrong_source_is_unsupported():
    assert by_status("The Q3 adjustment equals 18.0% [2].") == ["unsupported"]


def test_uncited_figure_flagged_and_plain_framing_skipped():
    assert by_status("Here is what the documents say.\nPrices rose 18.0% this year.") == ["uncited"]


def test_bullets_and_markdown_are_split_into_claims():
    text = "- **Trigger:** the Index moves by more than 5% [1].\n- **Outlook:** margins recover within two quarters [2]."
    assert by_status(text) == ["supported", "supported"]


def test_marker_after_full_stop_belongs_to_that_sentence():
    text = "The Contract Price is adjusted by the full movement. [1] Margins recover within two quarters. [2]"
    claims = check_claims(text, EV, CTX)
    assert [c["markers"] for c in claims] == [[1], [2]] and all(c["status"] == "supported" for c in claims)


def test_marker_on_next_line_and_shared_marker():
    text = ("- Trigger: The Contract Price is adjusted by the full movement.\n  [1]\n"
            "- The Index moved more than 5%. The Q3 adjustment equals 18.0% [1].\n"
            "Prices rose 12% last year.")
    assert [(c["status"], c["markers"]) for c in check_claims(text, EV, CTX)] == [
        ("supported", [1]), ("supported", [1]), ("supported", [1]), ("uncited", [])]


def one(claim, source):
    return check_claims(claim + " [1].", [Evidence(id="ev_1", source_name="x", snippet=source)])[0]


import pytest  # noqa: E402


@pytest.mark.parametrize("source,claim,status", [
    ("The annual price increase is capped at 5% for Services.", "The annual price increase is not capped at 5% for Services", "contradicted"),
    ("The Supplier shall not assign this Agreement without prior written consent.", "The Supplier shall assign the Agreement without prior written consent", "contradicted"),
    ("Kestrel paid Halden 2.4 million euros in March 2025.", "Halden paid Kestrel 2.4 million euros in March 2025", "contradicted"),
    ("Revenue was 40 million in 2023 and 52 million in 2024.", "Revenue was 52 million in 2023", "contradicted"),
    ("The fee is 250 USD per user per year.", "The fee is 250 USD per user per month", "contradicted"),
    ("The loan totals 3 million dollars.", "The loan totals 3 billion dollars", "unsupported"),
    ("The Buyer may terminate with 60 days notice.", "The Buyer must terminate with 60 days notice", "overstated"),
    ("The company expects revenue of 90 million in 2027.", "The company earned revenue of 90 million in 2027", "overstated"),
    ("Total debt was 1,500,000 USD.", "Total debt was 1.5 million USD", "supported"),
    ("The term is three years from the Effective Date.", "The term is 3 years from the Effective Date", "supported"),
    ("Mule deer have a black-tipped tail, whereas whitetail deer do not.", "Mule deer have a black-tipped tail, while whitetail deer do not", "supported"),
])
def test_same_words_different_meaning(source, claim, status):
    assert one(claim, source)["status"] == status


def test_a_wrong_citation_points_to_the_right_passage():
    c = check_claims("The Q3 adjustment equals +18.0% [2].", EV, CTX)[0]
    assert c["status"] == "unsupported" and c["elsewhere"] == 1


def test_sentences_about_the_answer_are_not_claims():
    assert check_claims("Here is a summary in 100 words:\nThe documents do not mention a 2027 budget [1].", EV, CTX) == []


def test_figures_worked_out_from_the_sentence_before():
    from src.contracts import Evidence
    from src.orchestrator.claims import check_claims
    table = "In thousands of euros\n| | FY26 | FY25 |\n| --- | --- | --- |\n| Purchases of property, plant and equipment | (6,215) | (4,108) |"
    ev = [Evidence(id="1", type="document", source_name="r.pdf", snippet=table)]
    said = "Orrin spent EUR 6,215 thousand on property, plant and equipment in FY26, up from EUR 4,108 thousand [1]. That is an increase of EUR {} thousand, or about {}% [1]."
    right, wrong = check_claims(said.format("2,107", 51), ev), check_claims(said.format("2,707", 71), ev)
    assert not right[1]["missing"] and any("minus" in n for n in right[1]["notes"])
    assert len(wrong[1]["missing"]) == 2


def test_saying_what_the_documents_leave_out_is_not_a_claim():
    from src.contracts import Evidence
    from src.orchestrator.claims import check_claims
    ev = [Evidence(id="1", type="document", source_name="r.pdf", snippet="Dividends paid were 3,000.")]
    assert check_claims("The extract doesn't use the term capital expenditure [1]. The evidence does not explain what drove the increase [1].", ev) == []


def test_headings_and_clause_numbers_are_not_figures():
    from src.contracts import Evidence
    from src.orchestrator.claims import check_claims
    ev = [Evidence(id="1", type="document", source_name="r.pdf", snippet="Clause 21. A party may ask for renegotiation.")]
    answer = ("### What Clause 21 allows\n**Clause 21 in short:**\nA party may ask for renegotiation [1].\n\n"
              "It does not define hardship or say whether 18.0% would qualify.\n\nThis follows from Clause 21 alone.\n\nThe price rose by 18.0% last year.")
    got = check_claims(answer, ev)
    assert [(c["text"][:9], c["status"]) for c in got] == [("A party m", "supported"), ("The price", "uncited")]


def test_growth_worked_out_from_a_table_row():
    from src.contracts import Evidence
    from src.orchestrator.claims import check_claims
    table = "| | FY26 | FY25 |\n|---|---|---|\n| Revenue | 84,310 | 79,204 |\n| Operating profit | 11,356 | 12,152 |"
    ev = [Evidence(id="1", type="document", source_name="r.pdf", snippet=table)]

    def status(s):
        return check_claims(f"{s} [1].", ev)[0]["status"]
    assert status("Revenue grew by about 6.4% in FY26") == "supported"
    assert status("Operating profit fell 6.6% in FY26") == "supported"
    assert status("Revenue fell by 6.4% in FY26") != "supported"        # wrong way
    assert status("Operating profit grew 6.4% in FY26") != "supported"  # another row's figure
    assert status("Revenue grew by 9.4% in FY26") != "supported"
    assert status("Revenue was 79,204 in FY25") == "supported"
    got = check_claims("Revenue was 79,204 in FY26 [1].", ev)[0]
    assert got["status"] == "contradicted" and "FY25, not FY26" in got["issues"][0]["say"]
