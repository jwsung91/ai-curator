import os
import sys
import json
from pathlib import Path
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from fetcher import (
    fetch_ros2_discourse, fetch_ros2_releases, fetch_robotics_infra_releases,
    fetch_nvidia_dev_blog, fetch_nvidia_blog,
    fetch_openai_news, fetch_google_deepmind,
    fetch_simon_willison, fetch_hackernews_devai, fetch_devai_releases,
    fetch_ieee_robotics, fetch_the_robot_report,
)
from article_fetcher import enrich_items
from ci_output import mark_published
from builder import generate_summary, save_to_markdown, validate_daily_report, build_daily_archive

SOURCES = [
    ('로보틱스', fetch_ros2_discourse),
    ('로보틱스', fetch_ros2_releases),
    ('로보틱스', fetch_robotics_infra_releases),
    ('로보틱스', fetch_nvidia_dev_blog),   # NVIDIA Developer Blog (robotics tag)
    ('AI',       fetch_openai_news),
    ('AI',       fetch_google_deepmind),
    ('AI',       fetch_simon_willison),
    ('AI',       fetch_hackernews_devai),
    ('AI',       fetch_devai_releases),
    ('트렌드',   fetch_ieee_robotics),
    ('트렌드',   fetch_the_robot_report),
    ('트렌드',   fetch_nvidia_blog),       # NVIDIA Blog (AI/로보틱스 필터)
]

SEEN_PATH = Path(__file__).parent / 'seen_links.json'
SEEN_WINDOW = 14  # days


def load_seen() -> dict:
    if SEEN_PATH.exists():
        return json.loads(SEEN_PATH.read_text())
    return {}


def save_seen(seen: dict, date_str: str, links: list[str]):
    seen[date_str] = links
    kept = dict(sorted(seen.items())[-SEEN_WINDOW:])
    SEEN_PATH.write_text(json.dumps(kept, indent=2, ensure_ascii=False))


def deduplicate(items: list, seen: dict) -> list:
    seen_links = {link for links in seen.values() for link in links}
    fresh = [item for item in items if item['link'] not in seen_links]
    skipped = len(items) - len(fresh)
    if skipped:
        print(f"  🔁 {skipped} already-reported items skipped")
    return fresh


def main():
    load_dotenv()
    dry_run = '--dry-run' in sys.argv
    if dry_run:
        print("🧪 Dry-run mode: reports and seen_links will not be written")
    print("🚀 Starting AI Curation Pipeline...")

    kst = timezone(timedelta(hours=9))
    now_kst = datetime.now(kst)
    date_str = now_kst.strftime('%Y-%m-%d')
    published_at = now_kst.isoformat(timespec='seconds')

    report_path = Path(__file__).parent.parent / 'reports' / 'daily' / f'{date_str}.md'
    if report_path.exists() and '--force' not in sys.argv and not dry_run:
        print(f"⏭️  Report for {date_str} already exists. Use --force to regenerate.")
        return

    try:
        all_items = []
        current_section = None
        for section, fetch_fn in SOURCES:
            if section != current_section:
                print(f"\n📡 [{section}]")
                current_section = section
            print(f"  - {fetch_fn.__name__}...")
            items = fetch_fn()
            for item in items:
                item['section_hint'] = section
            all_items.extend(items)

        print(f"\n📦 Collected: {len(all_items)}")

        seen = load_seen()
        all_items = deduplicate(all_items, seen)
        print(f"📦 After dedup: {len(all_items)}")

        if not all_items:
            print("⚠️  Nothing new today. Exiting.")
            return

        print("📄 Enriching source excerpts...")
        all_items = enrich_items(all_items)
        print("🤖 Generating report...")
        data = generate_summary(all_items, report_date=date_str)
        validate_daily_report(data, item_count=len(all_items))

        if dry_run:
            print("🧪 Dry-run result:")
            print(json.dumps({
                'date': date_str,
                'publishedAt': published_at,
                'summary': data.get('one_sentence_summary'),
                'item_count': len(all_items),
            }, ensure_ascii=False, indent=2))
            return

        print("📝 Saving...")
        save_to_markdown(data, date_str=date_str, published_at=published_at)

        # MD 저장 성공 후에만 JSON 저장 (weekly builder 용)
        json_path = Path(__file__).parent.parent / 'reports' / 'daily' / f'{date_str}.json'
        json_path.write_text(
            json.dumps(
                build_daily_archive(data, date_str, published_at),
                ensure_ascii=False,
                indent=2,
            ),
            encoding='utf-8',
        )

        save_seen(seen, date_str, [item['link'] for item in all_items])
        mark_published(date_str)
        print("✅ Done!")

    except Exception as e:
        print(f"❌ Failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
