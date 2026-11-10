"""A parent run's sanitized result can schedule at most one delayed retry."""
from datetime import datetime
import json
import os
from pathlib import Path
import time
from zoneinfo import ZoneInfo


def seconds_until_retry(result, current):
    if result.get('status') != 'failed' or not result.get('retryable') or result.get('check_only'):
        return None
    if result.get('date') != current.astimezone(ZoneInfo('Asia/Seoul')).date().isoformat():
        return None
    try:
        due = datetime.fromisoformat(result['retry_at'])
        finished = datetime.fromisoformat(result['finished_at'])
        if due.tzinfo is None or finished.tzinfo is None:
            return None
        if abs((due - finished).total_seconds() - 3600) > 5:
            return None
        seconds = (due - current).total_seconds()
        return max(0, min(seconds, 3600)) if seconds >= -3600 else None
    except (KeyError, ValueError, TypeError):
        return None


def main():
    paths = list(Path('parent-result').rglob('happy-result.json'))
    if len(paths) != 1:
        return
    try:
        result = json.loads(paths[0].read_text())
        delay = seconds_until_retry(result, datetime.now(ZoneInfo('Asia/Seoul')))
    except (ValueError, OSError):
        return
    if delay is None:
        return
    print('후기 로그인 실패: 실패 시각으로부터 1시간 후 1회 재시도 대기', flush=True)
    time.sleep(delay)
    with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
        f.write('retry=true\n')


if __name__ == '__main__':
    main()
