"""Tell the GitHub Actions workflow which report this run actually wrote."""
import os


def mark_published(report_id: str):
    """Set the step output `published`; the notify steps run only when it is set.

    Call this only after the report is saved. A run that skips generation also exits 0,
    so step success alone does not mean there is something to announce.
    """
    output_path = os.getenv('GITHUB_OUTPUT')
    if output_path:
        with open(output_path, 'a', encoding='utf-8') as output:
            output.write(f'published={report_id}\n')
