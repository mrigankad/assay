"""Makes the two sample PDFs used in the quick start. Everything in them is invented. Run: python samples/make_samples.py"""

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

H1 = ParagraphStyle("h1", fontName="Times-Bold", fontSize=17, leading=22, spaceAfter=12)
H2 = ParagraphStyle("h2", fontName="Times-Bold", fontSize=12.5, leading=17, spaceBefore=12, spaceAfter=6)
P = ParagraphStyle("p", fontName="Times-Roman", fontSize=11, leading=16, spaceAfter=8)


def build(name: str, foot: str, story: list) -> None:
    def footer(c, d):
        c.setFont("Times-Roman", 8.5)
        c.drawString(25 * mm, 14 * mm, foot)
        c.drawRightString(185 * mm, 14 * mm, str(d.page))
    out = Path(__file__).parent / name
    SimpleDocTemplate(str(out), pagesize=A4, leftMargin=25 * mm, rightMargin=25 * mm, topMargin=24 * mm, bottomMargin=24 * mm,
                      title=foot, author="Assay samples", invariant=1).build(story, onFirstPage=footer, onLaterPages=footer)
    print(out)


def text(*paras: str) -> list:
    return [Paragraph(p, H2 if p.isupper() or p.startswith("Clause") else P) for p in paras]


def table(rows: list, widths: list) -> Table:
    return Table(rows, colWidths=[w * mm for w in widths], hAlign="LEFT", style=TableStyle([
        ("FONT", (0, 0), (-1, -1), "Times-Roman", 10.5), ("FONT", (0, 0), (-1, 0), "Times-Bold", 10.5), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, "black"), ("LINEBELOW", (0, 1), (-1, -1), 0.25, "grey"), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))


build("kestrel_supply_agreement.pdf", "Kestrel Metals and Orrin Works: Supply agreement", [
    Paragraph("Supply agreement", H1),
    *text("Between Kestrel Metals Ltd (the Supplier) and Orrin Works Ltd (the Buyer), dated 12 March 2025.",
          "Clause 1. Definitions", "\"Contract Price\" means the price per tonne set out in Schedule 2.",
          "\"Index\" means the published HRC Index for hot rolled coil.", "\"Term\" means three years from 1 April 2025.",
          "Clause 4. Orders", "The Buyer may order up to 1,200 tonnes in any Quarter. The Supplier may accept larger orders at its option.",
          "Clause 7. Payment", "The Buyer shall pay each valid invoice within 45 days of receipt. Late payments bear interest at 6% a year.",
          "Clause 12. Late delivery", "If Goods arrive more than ten Business Days late, the Buyer may claim 1% of the order value for each full week of delay, up to 8% of the order value."),
    PageBreak(),
    *text("Clause 18. Ending the agreement", "Either party may end this agreement by giving 90 days' written notice after the first anniversary.",
          "Clause 21. Hardship", "If a change in the Contract Price makes performance excessively onerous for a party, that party may ask for renegotiation. The parties shall meet within 20 Business Days."),
    PageBreak(),
    Paragraph("Annex C: Price adjustment", H1),
    *text("C.1 The Contract Price for Goods listed in Schedule 2 shall be reviewed on the first Business Day of each Quarter during the Term.",
          "C.2 Review shall reference the published HRC Index for the preceding Quarter, averaged over all trading days.",
          "C.3 Where the Index has moved by more than five per cent (5%), the Contract Price shall be adjusted by the full movement, effective from 1 July 2026 and applying for the remainder of the three-year Term. The Q3 adjustment equals +18.0%.",
          "C.4 Adjustments shall not be capped and shall not be subject to renegotiation except under Clause 21 (Hardship).",
          "C.5 The Supplier shall issue a revised price schedule within ten Business Days of each review.",
          "C.6 Notices under this Annex shall be given in writing to the addresses in Clause 30."),
    PageBreak(),
    Paragraph("Schedule 2: Goods and prices", H1),
    table([["Goods", "Price per tonne (EUR)", "Minimum order (tonnes)"], ["Hot rolled coil, 2 mm", "640", "25"], ["Hot rolled coil, 4 mm", "615", "25"], ["Pickled coil", "705", "10"]], [70, 45, 45]),
])

build("orrin_annual_report_extract.pdf", "Orrin Works: Annual report FY26, extract", [
    Paragraph("Management discussion", H1),
    *text("MARGIN", "Gross margin fell from 41.2% to 37.9% in Q3, mainly because of higher steel coil costs and inbound freight.",
          "Management views the cost increase as temporary commodity pressure and expects margins to recover within two quarters as input prices normalise.",
          "Halden Logistics introduced a fuel surcharge on inbound freight from August 2026.",
          "OUTLOOK", "The company may open a second plant in 2027, subject to board approval. No commitment has been made."),
    PageBreak(),
    Paragraph("Consolidated income statement", H1), Paragraph("In thousands of euros", P),
    table([["", "FY26", "FY25"], ["Revenue", "84,310", "79,204"], ["Cost of sales", "(51,850)", "(46,572)"], ["Gross profit", "32,460", "32,632"], ["Operating expenses", "(21,104)", "(20,480)"], ["Operating profit", "11,356", "12,152"]], [70, 40, 40]),
    Spacer(1, 14), Paragraph("Consolidated cash flow statement", H1), Paragraph("In thousands of euros", P),
    table([["", "FY26", "FY25"], ["Cash from operations", "13,902", "14,377"], ["Purchases of property, plant and equipment", "(6,215)", "(4,108)"], ["Dividends paid", "(3,000)", "(2,800)"]], [90, 30, 30]),
])
