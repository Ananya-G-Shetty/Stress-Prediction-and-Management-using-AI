import io
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.graphics.shapes import Drawing, String
from reportlab.graphics.charts.barcharts import VerticalBarChart


GOLD = colors.HexColor('#C9A227')
BROWN = colors.HexColor('#78350F')
CREAM = colors.HexColor('#FFFBF0')
GREEN = colors.HexColor('#16A34A')
GREEN_BG = colors.HexColor('#DCFCE7')
AMBER = colors.HexColor('#D97706')
AMBER_BG = colors.HexColor('#FEF3C7')
RED = colors.HexColor('#DC2626')
RED_BG = colors.HexColor('#FEE2E2')
SLATE = colors.HexColor('#374151')
MUTED = colors.HexColor('#6B7280')
BORDER = colors.HexColor('#E5E7EB')


def _stress_color(level):
    if level == 'Low':
        return GREEN
    if level == 'Medium':
        return AMBER
    return RED


def _build_lifestyle_chart(lifestyle_items):
    """Build a ReportLab grouped bar chart comparing Day 1 vs Day 7 key lifestyle metrics."""
    chart_keys = {'sleep_duration', 'sleep_quality', 'water_intake_liters', 'caffeine_intake'}
    picked = [p for p in lifestyle_items if p['key'] in chart_keys]
    if not picked:
        picked = lifestyle_items[:4]
    if not picked:
        return None

    drawing = Drawing(460, 155)
    bc = VerticalBarChart()
    bc.x = 45
    bc.y = 32
    bc.height = 100
    bc.width = 390
    bc.data = [
        [float(p['day1']) for p in picked],
        [float(p['day7']) for p in picked],
    ]
    bc.bars[0].fillColor = AMBER
    bc.bars[1].fillColor = GREEN
    bc.strokeColor = BORDER
    bc.valueAxis.valueMin = 0
    max_val = max([p['day1'] for p in picked] + [p['day7'] for p in picked] + [10])
    bc.valueAxis.valueMax = round(max_val * 1.2, 1)
    bc.categoryAxis.categoryNames = [p['label'].replace(' Before Bed', '') for p in picked]
    bc.categoryAxis.labels.fontSize = 8
    bc.valueAxis.labels.fontSize = 8
    drawing.add(bc)
    drawing.add(String(45, 140, 'Day 1 (Amber) vs Day 7 (Green) Key Metrics', fontSize=9, fillColor=BROWN))
    return drawing


def _build_completion_chart(daily_breakdown):
    """Build a ReportLab bar chart showing Day 2-Day 6 habit completion % (0 shown only as Missing label)."""
    drawing = Drawing(460, 145)
    bc = VerticalBarChart()
    bc.x = 45
    bc.y = 30
    bc.height = 95
    bc.width = 390
    values = [float(d['completion_pct']) if d['logged'] and d['completion_pct'] is not None else 0.0 for d in daily_breakdown]
    bc.data = [values]
    bc.bars[0].fillColor = GOLD
    bc.valueAxis.valueMin = 0
    bc.valueAxis.valueMax = 100
    bc.valueAxis.valueStep = 25
    bc.categoryAxis.categoryNames = [
        f"{d['label']}" if d['logged'] else f"{d['label']} (Missing)"
        for d in daily_breakdown
    ]
    bc.categoryAxis.labels.fontSize = 8
    bc.valueAxis.labels.fontSize = 8
    drawing.add(bc)
    drawing.add(String(45, 132, 'Days 2-6 Daily Habit Completion % (Unlogged days marked Missing)', fontSize=9, fillColor=BROWN))
    return drawing


def generate_weekly_pdf(analytics, user_name):
    """Render a downloadable, multi-section Weekly Progress PDF using ReportLab."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"7-Day Wellness Progress Report - {user_name}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'ReportTitle', parent=styles['Heading1'], fontSize=18, textColor=colors.white, spaceAfter=4
    )
    subtitle_style = ParagraphStyle(
        'ReportSub', parent=styles['Normal'], fontSize=9.5, textColor=colors.HexColor('#FEF3C7')
    )
    section_style = ParagraphStyle(
        'SectionHead', parent=styles['Heading2'], fontSize=13, textColor=BROWN, spaceBefore=12, spaceAfter=6
    )
    body_style = ParagraphStyle(
        'Body', parent=styles['Normal'], fontSize=9.5, textColor=SLATE, leading=13.5
    )
    note_style = ParagraphStyle(
        'Note', parent=styles['Normal'], fontSize=8.5, textColor=MUTED, leading=12
    )

    story = []
    sc = analytics['stress_comparison']
    op = analytics['overall_progress']

    # Header Banner
    banner_table = Table(
        [[
            Paragraph("7-Day Wellness Progress &amp; Comparative Report", title_style),
        ], [
            Paragraph(
                f"Member: <b>{user_name}</b> &nbsp;|&nbsp; Cycle: <b>{analytics.get('start_date', '')} to {analytics.get('end_date', '')}</b> "
                f"&nbsp;|&nbsp; Outcome: <b>{sc['category_change']}</b>",
                subtitle_style
            )
        ]],
        colWidths=[178 * mm],
    )
    banner_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), BROWN),
        ('TOPPADDING', (0, 0), (-1, 0), 12),
        ('BOTTOMPADDING', (0, 1), (-1, 1), 12),
        ('LEFTPADDING', (0, 0), (-1, -1), 14),
        ('RIGHTPADDING', (0, 0), (-1, -1), 14),
    ]))
    story.append(banner_table)
    story.append(Spacer(1, 8))

    # Wellness Indicator Disclaimer
    disc_table = Table([[Paragraph(analytics['disclaimer'], note_style)]], colWidths=[178 * mm])
    disc_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), AMBER_BG),
        ('BOX', (0, 0), (-1, -1), 0.75, AMBER),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('LEFTPADDING', (0, 0), (-1, -1), 10),
        ('RIGHTPADDING', (0, 0), (-1, -1), 10),
    ]))
    story.append(disc_table)

    # 1. Day 1 vs Day 7 Stress Comparison
    story.append(Paragraph("1. Day 1 Initial vs. Day 7 Final Assessment", section_style))
    cmp_table = Table(
        [
            ['Day 1 Initial Stress', 'Day 7 Final Stress', 'Category Change', 'Days 2-6 Logged'],
            [
                f"{sc['day1_level']} ({sc['day1_date']})",
                f"{sc['day7_level']} ({sc['day7_date']})",
                sc['category_change'],
                f"{op['logged_days_count']} / {op['total_tracking_days']} days",
            ],
        ],
        colWidths=[46 * mm, 46 * mm, 46 * mm, 40 * mm],
    )
    cmp_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), BROWN),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('BACKGROUND', (0, 1), (-1, 1), CREAM),
        ('TEXTCOLOR', (0, 1), (0, 1), _stress_color(sc['day1_level'])),
        ('TEXTCOLOR', (1, 1), (1, 1), _stress_color(sc['day7_level'])),
        ('FONTNAME', (0, 1), (2, 1), 'Helvetica-Bold'),
        ('GRID', (0, 0), (-1, -1), 0.5, BORDER),
        ('TOPPADDING', (0, 0), (-1, -1), 7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(cmp_table)
    story.append(Spacer(1, 5))
    story.append(Paragraph(sc['explanation'], body_style))

    # Predicted Dosha Section (from Daily Stress Tracker + Lifestyle)
    dosha_pred = analytics.get('dosha_prediction') or {}
    if dosha_pred:
        story.append(Paragraph("Predicted Ayurvedic Dosha (From Daily Stress Tracker &amp; Habits)", section_style))
        d_scores = dosha_pred.get('scores', {})
        dosha_tbl = Table(
            [
                ['Predicted Dosha', 'Element', 'Vata / Pitta / Kapha Split', 'Data Source'],
                [
                    dosha_pred.get('dosha', 'Vata'),
                    dosha_pred.get('element', ''),
                    f"Vata {d_scores.get('Vata', 0)}%  |  Pitta {d_scores.get('Pitta', 0)}%  |  Kapha {d_scores.get('Kapha', 0)}%",
                    dosha_pred.get('source', 'Daily Stress Tracker'),
                ],
            ],
            colWidths=[34 * mm, 32 * mm, 66 * mm, 46 * mm],
        )
        dosha_tbl.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), BROWN),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8.5),
            ('BACKGROUND', (0, 1), (-1, 1), CREAM),
            ('FONTNAME', (0, 1), (0, 1), 'Helvetica-Bold'),
            ('GRID', (0, 0), (-1, -1), 0.4, BORDER),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ('LEFTPADDING', (0, 0), (-1, -1), 7),
        ]))
        story.append(dosha_tbl)
        story.append(Spacer(1, 4))
        story.append(Paragraph(f"{dosha_pred.get('reason', '')} <b>Care Focus:</b> {dosha_pred.get('care_tip', '')}", body_style))

    # 2. Lifestyle Parameter Comparison + Chart
    story.append(Paragraph("2. Lifestyle Parameter Comparison (Day 1 vs. Day 7)", section_style))
    life_rows = [['Parameter', 'Day 1', 'Day 7', 'Change']]
    for item in analytics['lifestyle_comparison']:
        life_rows.append([item['label'], item['day1_display'], item['day7_display'], item['delta_display']])
    for t in analytics.get('time_comparison', []):
        life_rows.append([t['label'], t['day1_display'], t['day7_display'], 'Schedule'])

    life_table = Table(life_rows, colWidths=[56 * mm, 40 * mm, 40 * mm, 42 * mm])
    life_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), BROWN),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8.5),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, CREAM]),
        ('GRID', (0, 0), (-1, -1), 0.4, BORDER),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING', (0, 0), (-1, -1), 7),
    ]))
    story.append(life_table)
    story.append(Spacer(1, 8))

    life_chart = _build_lifestyle_chart(analytics['lifestyle_comparison'])
    if life_chart:
        story.append(life_chart)

    # 3. Days 2-6 Daily Tracking Summary + Completion Chart
    story.append(Paragraph("3. Days 2-6 Daily Tracking (Food Diet, Routine, Health &amp; Mood)", section_style))
    day_rows = [['Day & Date', 'Completion', 'Sleep / Water', 'Food Diet & Routine', 'Health / Mood']]
    for d in analytics['daily_breakdown']:
        if not d['logged']:
            day_rows.append([f"{d['label']} ({d['date']})", 'Missing', 'Missing', 'Missing', 'Missing'])
        else:
            food_txt = d.get('diet_habits') or '—'
            if d.get('food_notes'):
                food_txt = f"{food_txt}: {d['food_notes'][:45]}"
            routine_txt = d.get('routine_status') or '—'
            day_rows.append([
                f"{d['label']} ({d['date']})",
                f"{d['completion_pct']}%",
                f"{d['sleep_duration']}h (Q{d['sleep_quality']})\n{d['water_intake_liters']}L • {d['screen_time']}m scr",
                Paragraph(f"{food_txt}<br/><i>Routine: {routine_txt}</i>", note_style),
                Paragraph(f"{d.get('health_status', 'Steady')}<br/>Mood: {d['mood']} ({d['self_reported_stress']})", note_style),
            ])

    day_table = Table(day_rows, colWidths=[30 * mm, 20 * mm, 30 * mm, 56 * mm, 42 * mm])
    day_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), BROWN),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, CREAM]),
        ('GRID', (0, 0), (-1, -1), 0.4, BORDER),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(day_table)
    story.append(Spacer(1, 8))
    story.append(_build_completion_chart(analytics['daily_breakdown']))

    # 4. Recommendation Adherence & Overall Progress
    story.append(Paragraph("4. Recommendation Adherence &amp; Overall Weekly Progress", section_style))
    rec_rows = [['Recommended Activity', 'Followed', 'Partial', 'Not Followed', 'No Record']]
    for r in analytics['recommendation_tracking']['items']:
        rec_rows.append([
            Paragraph(r['title'], note_style),
            str(r['followed']),
            str(r['partially_followed']),
            str(r['not_followed']),
            str(r['no_record']),
        ])
    rec_table = Table(rec_rows, colWidths=[82 * mm, 24 * mm, 22 * mm, 26 * mm, 24 * mm])
    rec_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), BROWN),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8.2),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, CREAM]),
        ('GRID', (0, 0), (-1, -1), 0.4, BORDER),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(rec_table)
    story.append(Spacer(1, 6))

    avg_comp_txt = f"{op['weekly_avg_completion']}%" if op['weekly_avg_completion'] is not None else "No daily logs recorded"
    story.append(Paragraph(
        f"<b>Overall Activity Counts (Days 2-6):</b> Completed: <b>{op['completed_activities']}</b> &nbsp;|&nbsp; "
        f"Partial: <b>{op['partial_activities']}</b> &nbsp;|&nbsp; Missed: <b>{op['missed_activities']}</b> &nbsp;|&nbsp; "
        f"Unlogged/Missing: <b>{op['unlogged_activities']}</b> &nbsp;|&nbsp; Weekly Avg Completion: <b>{avg_comp_txt}</b>",
        body_style
    ))

    # 5. Personalized Next Steps
    story.append(Paragraph("5. Personalized Next Steps", section_style))
    for step in analytics['next_steps']:
        story.append(Paragraph(f"• <b>{step['focus']}:</b> {step['detail']}", body_style))
        story.append(Spacer(1, 3))

    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()
