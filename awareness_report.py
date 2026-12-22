"""Arabic participant report for the REFD project."""
from pathlib import Path

from fpdf import FPDF

from seasonal_offers import COLUMNS, offer_caption, offer_note, offer_rows, select_offers


ROOT = Path(__file__).resolve().parent
REPORT_LAYOUT = 6
GREEN = (19, 94, 64)
GOLD = (174, 137, 62)
TEXT = (37, 48, 42)
MUTED = (78, 90, 80)
PALE = (244, 247, 242)
WHITE = (255, 255, 255)


def new_document():
    pdf = FPDF()
    pdf.set_title("REFD | Personal financial awareness report")
    pdf.set_margins(17, 15, 17)
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_font("NotoArabic", fname=str(ROOT / "fonts" / "NotoSansArabic.ttf"))
    pdf.set_text_shaping(True)
    return pdf


def participant_label(pdf, participant_id):
    pdf.set_xy(18, 35)
    pdf.set_font("NotoArabic", size=10)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(133, 7, f"المشارك رقم {participant_id}", align="R", new_x="LMARGIN", new_y="NEXT")


def add_personal_report(pdf, result, *, participant_id=None, reserve_label=False):
    pdf.add_page()

    def text(x, y, width, words, size=11.5, line=7, color=TEXT, align="R", latin=False):
        pdf.set_xy(x, y)
        pdf.set_font("Helvetica" if latin else "NotoArabic", size=size)
        pdf.set_text_color(*color)
        pdf.multi_cell(width, line, words, align=align, new_x="LMARGIN", new_y="NEXT")
        return pdf.get_y()

    def rule(y, color=GOLD, weight=0.32):
        pdf.set_draw_color(*color)
        pdf.set_line_width(weight)
        pdf.line(17, y, 193, y)

    def section(y, title):
        end = text(17, y, 176, title, 15, 9, GREEN)
        rule(end + 1)
        return end + 3.5

    pdf.image(str(ROOT / "refd-mark.png"), x=160, y=14, w=30)
    text(18, 21 if participant_id is None and not reserve_label else 16, 133, "تقرير الوعي المالي", 24, 16, GREEN)
    if participant_id is not None:
        participant_label(pdf, participant_id)
    rule(54, weight=0.75)

    difficulty = (
        "تشير إجاباتك إلى أنك قد تواجه صعوبة متكررة في تغطية مصاريفك في نهاية الشهر."
        if result["spending"] else
        "تشير إجاباتك إلى أنك غالبا ما تستطيع تغطية مصاريفك في نهاية الشهر."
    )
    mood = (
        "يبدو أن تغير مزاجك نادرا ما يؤثر في قرارك بالشراء.",
        "يبدو أن مزاجك قد يؤثر في قرارك بالشراء في بعض الأحيان.",
        "يبدو أن مزاجك كثيرا ما يؤثر في قرارك بالشراء.",
    )[result["behavior"]]

    pdf.set_fill_color(*GREEN)
    pdf.rect(17, 59, 176, 9, style="F")
    text(145, 59, 46, "المؤشر", 11, 9, WHITE)
    text(19, 59, 121, "ماذا تعني نتيجتك؟", 11, 9, WHITE)
    y = 68
    for index, (name, statement) in enumerate((("وضعك المالي", difficulty), ("نمط الشراء", mood))):
        if index == 0:
            pdf.set_fill_color(*PALE)
            pdf.rect(17, y, 176, 17, style="F")
        text(145, y + 3, 46, name, 12, 8, GREEN)
        text(19, y + 1.7, 121, statement, 11.5, 6.7)
        y += 17
        rule(y, (215, 223, 214), 0.22)

    y = section(y + 5, "قراءة في عاداتك")
    spending_action = ("إذا ضاق عليك المصروف قرب نهاية الشهر فابدأ بحساب ما تبقى للضروريات."
                       if result["spending"] else
                       "حين تكفيك ميزانيتك حتى نهاية الشهر قد يساعدك تحديد مبلغ صغير للادخار من البداية.")
    mood_action = (
        "راجع حاجتك إلى السلعة حتى عندما تكون مرتاحا لقرار الشراء.",
        "إذا تغير رأيك في شراء سلعة مع تغير مزاجك فأجل القرار إلى اليوم التالي.",
        "عندما تشعر برغبة مفاجئة في الشراء اترك السلعة في قائمة الرغبات وراجعها في اليوم التالي.",
    )[result["behavior"]]
    y = text(17, y, 176, spending_action + " " + mood_action)

    tips = result["recommendations"]["tips"]
    y = section(y + 4, "نصيحة عند التسوق")
    y = text(17, y, 176, tips[2])
    y = section(y + 4, "خطوات لتنظيم مصروفك")
    for tip in tips[:2]:
        pdf.set_fill_color(*GOLD)
        pdf.ellipse(190, y + 3, 1.4, 1.4, style="F")
        y = text(17, y, 171, tip) + 1.2

    budget, day = result.get("purchase_budget"), result.get("offer_date")
    offers = select_offers(budget, result.get("offer_category"), day)
    pdf.set_y(y)
    if pdf.will_page_break(74 if offers else 45):
        pdf.add_page()
        y = 16
    y = section(y + 4, "عروض المناسبات")
    y = text(17, y, 176, offer_caption(budget, day), 9.5, 6.5, MUTED) + 1.5
    if offers:
        columns = ((145, 46), (93, 52), (66, 27), (18, 48))
        pdf.set_fill_color(*GREEN)
        pdf.rect(17, y, 176, 8, style="F")
        for (x, width), name in zip(columns, COLUMNS):
            text(x, y, width, name, 10, 8, WHITE, "C")
        y += 8
        for index, row in enumerate(offer_rows(offers)):
            if index % 2 == 0:
                pdf.set_fill_color(*PALE)
                pdf.rect(17, y, 176, 8, style="F")
            for i, ((x, width), value) in enumerate(zip(columns, row)):
                text(x, y, width, value, 10, 8, TEXT, "C", latin=i >= 2)
            y += 8
        rule(y, weight=0.25)
        y += 2
    text(17, y, 176, offer_note(offers), 9.5, 6.3, MUTED)


def prediction_pdf(result, *, participant_id=None):
    pdf = new_document()
    add_personal_report(pdf, result, participant_id=participant_id)
    return bytes(pdf.output())
