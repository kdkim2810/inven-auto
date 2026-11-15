"""Download official public FilterBlade exports without an account or AI service."""
import argparse
import json
from pathlib import Path
import re
import zipfile

URL = 'https://www.filterblade.xyz/?game=Poe1'


def inspect_export(path):
    result = []
    with zipfile.ZipFile(path) as archive:
        for level in (3, 4, 5):
            entries = [entry for entry in archive.infolist() if re.fullmatch(
                rf'FilterBlade_{level}_[^/\\]+\.filter', entry.filename)]
            if len(entries) != 1 or not 10_000 < entries[0].file_size < 5_000_000:
                raise ValueError('Missing, duplicate or oversized filter export')
            data = archive.read(entries[0])
            text = data.decode('utf-8-sig')
            if not re.search(rf'(?m)^# TYPE:\s+{level}-', text):
                raise ValueError('Wrong strictness in export')
            version = re.search(r'(?m)^# VERSION:\s+(\S+)', text)
            rules = len(re.findall(r'(?m)^(Show|Hide)\b', text))
            if not version or 'NeverSink' not in text or rules < 100:
                raise ValueError('Invalid or incomplete filter')
            result.append({'level': level, 'bytes': len(data),
                           'version': version[1], 'rules': rules})
    if len({item['version'] for item in result}) != 1:
        raise ValueError('Mixed export versions')
    return result


def download(folder):
    from playwright.sync_api import sync_playwright
    folder.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(accept_downloads=True)
        page.set_default_timeout(60000)
        try:
            response = page.goto(URL, wait_until='domcontentloaded', timeout=60000)
            print('FilterBlade HTTP status:', response.status if response else None)
            # Standard browser only: no stealth, challenge solving or proxy rotation.
            page.locator('#navBarBtndownload').wait_for(state='visible')
            if 'verify you are human' in page.locator('body').inner_text().lower():
                raise RuntimeError('Site requests human verification; stopping')
            close = page.get_by_role('button', name='Close (Escape)', exact=True)
            if close.count() and close.first.is_visible():
                close.first.click()
            if page.locator('#gameTypeSelector option:checked').inner_text() != 'PoE 1':
                raise RuntimeError('Wrong game selected')
            page.locator('#navBarBtndownload').click()
            page.get_by_role('button', name='Continue without saving', exact=True).click()
            with page.expect_download(timeout=60000) as pending:
                page.get_by_role('button', name='Get all strictnesses', exact=True).click()
            destination = folder / 'filterblade-export.zip'
            pending.value.save_as(destination)
            result = inspect_export(destination)
            (folder / 'download-result.json').write_text(json.dumps(result), encoding='utf-8')
            print(json.dumps(result))
            return destination
        except Exception:
            (folder / 'failure-page.txt').write_text(page.locator('body').inner_text()[:2000], encoding='utf-8')
            page.screenshot(path=str(folder / 'failure-page.png'))
            raise
        finally:
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path('poe-download'))
    download(parser.parse_args().output)
