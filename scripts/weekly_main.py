import os
import sys
from pathlib import Path
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from ci_output import mark_published
from weekly_builder import get_week_dates, read_week_data, generate_weekly_summary, save_weekly_to_markdown

MIN_DAILY_REPORTS = 3


def week_reference(argv, tz):
    """`--week 2026-W51` regenerates a past week (its Friday is the reference); default is now."""
    if '--week' not in argv:
        return datetime.now(tz)
    label = argv[argv.index('--week') + 1]
    year, week = label.upper().split('-W')
    return datetime.fromisocalendar(int(year), int(week), 5).replace(tzinfo=tz)


def main():
    load_dotenv()
    force = '--force' in sys.argv

    kst   = timezone(timedelta(hours=9))
    today = week_reference(sys.argv, kst)

    monday_dt   = today - timedelta(days=today.weekday())
    iso         = monday_dt.isocalendar()
    year, week_number = iso[0], iso[1]
    week_str    = f'{year}-W{week_number:02d}'

    report_path = Path(__file__).parent.parent / 'reports' / 'weekly' / f'{week_str}.md'
    if report_path.exists() and not force:
        print(f'⏭️  Weekly report {week_str} already exists. Use --force to regenerate.')
        return

    print(f'🚀 Starting Weekly Curation Pipeline... ({week_str})')

    week_dates = get_week_dates(today)
    print(f'📅 Week: {week_dates[0]} ~ {week_dates[-1]}')

    week_data = read_week_data(week_dates)

    if len(week_data) < MIN_DAILY_REPORTS:
        print(f'::warning::Weekly report {week_str} skipped: only {len(week_data)} daily reports found (minimum {MIN_DAILY_REPORTS}).')
        return

    total_items = sum(len(d['items']) for d in week_data)
    print(f'📦 Loaded {len(week_data)} daily reports ({total_items} items total)')

    try:
        print('🤖 Generating weekly report...')
        data = generate_weekly_summary(week_data)

        print('📝 Saving...')
        save_weekly_to_markdown(data, week_data, today)
        mark_published(week_str)
        print('✅ Done!')

    except Exception as e:
        print(f'❌ Failed: {e}')
        sys.exit(1)


if __name__ == '__main__':
    main()
