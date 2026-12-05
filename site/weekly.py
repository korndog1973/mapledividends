"""Build the homepage digest from the same verified data as the calendar."""
from datetime import date, timedelta


def weekly_digest(today, upcoming, changes, companies, money, date_label):
    monday = today - timedelta(days=today.weekday())
    if today.weekday() >= 5:
        monday += timedelta(days=7)
    sunday = monday + timedelta(days=6)
    start = max(today, monday).isoformat()
    rows = []
    seen = set()
    for row in upcoming:
        if not start <= row['ex'] <= sunday.isoformat():
            continue
        if not row['regular'] or row['ticker'] in seen:
            continue
        rows.append(row)
        seen.add(row['ticker'])
        if len(rows) == 3:
            break

    spotlight = None
    by_ticker = {item['ticker']: item for item in companies}
    for row in rows:
        company = by_ticker.get(row['ticker'])
        if not company or company['fq'] not in ('Monthly', 'Quarterly', 'Semi-annual', 'Annual'):
            continue
        regs = company['regs']
        # Do not cross currencies or display a newer payout than this week's date.
        as_of = [item for item in regs if item['record'] <= row['ex']]
        if not as_of or as_of[0]['record'] != row['ex'] or as_of[0]['currency'] not in ('CAD', 'USD'):
            continue
        cur = as_of[0]['currency']
        points = []
        for item in as_of:
            if item['currency'] != cur:
                break
            points.append(item)
            if len(points) == 4:
                break
        if len(points) < 2 or max(item['amount'] for item in points) <= 0:
            continue
        high = max(item['amount'] for item in points)
        spotlight = dict(row, frequency=company['fq'], points=[
            dict(date=date_label(item['record']), amount=money(item['amount'], cur),
                 bar=round(item['amount']/high*100, 2))
            for item in reversed(points)
        ])
        break

    # Never pass off an older declaration as a change made this week.
    latest = next((change for change in changes
                   if today - timedelta(days=28) <= date.fromisoformat(change['filed']) <= today), None)
    return dict(start=date_label(monday), end=date_label(sunday), upcoming=rows,
                change=latest, spotlight=spotlight)
