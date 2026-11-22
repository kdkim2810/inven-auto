"""Publish public filters and reclaim acknowledged delivery revisions without ChatGPT."""
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re

from filterblade_download import download
from poe_filters import build, digest, FILE_NAMES

FOLDER = '1AyKygeqYiprmuBI8Uadj4payMi9wMrR0'
CLOUD = '1cH9HAGVF6hOQ_KQ1MMEqDPmPXvFo62_b'
PC = '1RN0HnE4vGNDyBZa7kPwe2Z1y3cdm8b0s'
# The original user audio stays on the PC; CI never downloads or redistributes it.
SOUND_HASH = '8edc73660744f05a20ae2965b117b51c39985d335fe718d374f185c7634e0226'
API = 'https://www.googleapis.com/drive/v3/files/'


def acknowledgement_matches(pc, package, now):
    try:
        checked = datetime.fromisoformat(pc['checked_at'].replace('Z', '+00:00'))
        hashes = {f['name']: f['sha256'] for f in package['files']}
        hashes['coldplay.mp3'] = package['required_sound_sha256']
        return (pc['status'] == 'ok' and type(pc['updater_version']) is int and pc['updater_version'] >= 3
                and checked.tzinfo is not None and 0 <= (now - checked).total_seconds() <= 7200
                and pc['bundle_id'] == package['bundle_id'] and pc['installed_hashes'] == hashes)
    except (KeyError, ValueError, TypeError, AttributeError):
        return False


def validate_delivery(package):
    if package.get('schema') != 2 or not re.fullmatch(r'[a-f0-9]{64}', package.get('bundle_id', '')):
        raise ValueError('Invalid delivery metadata')
    if package.get('status') == 'consumed':
        if set(package) != {'schema', 'status', 'bundle_id'}:
            raise ValueError('Unexpected consumed delivery fields')
        return
    if package.get('required_sound_sha256') != SOUND_HASH:
        raise ValueError('Wrong installed sound hash')
    files = package['files']
    if len(files) != 3 or {f['name'] for f in files} != set(FILE_NAMES.values()):
        raise ValueError('Unexpected delivery files')
    for item in files:
        data = base64.b64decode(item['content_base64'], validate=True)
        if not 10000 < len(data) < 5000000 or digest(data) != item['sha256']:
            raise ValueError('Invalid delivery checksum')


class Drive:
    def __init__(self, session):
        self.session = session

    def metadata(self, file_id, name):
        response = self.session.get(API + file_id, params={
            'fields': 'id,name,parents,modifiedTime,version,headRevisionId,capabilities(canEdit,canReadRevisions,canDownload)'}, timeout=30)
        response.raise_for_status()
        item = response.json()
        if item['id'] != file_id or item['name'] != name or item.get('parents') != [FOLDER]:
            raise ValueError('Drive target identity changed')
        return item

    def read(self, file_id):
        response = self.session.get(API + file_id, params={'alt': 'media'}, timeout=30)
        response.raise_for_status()
        if len(response.content) > 25000000:
            raise ValueError('Oversized Drive response')
        return json.loads(response.content.decode('utf-8-sig'))

    def write(self, file_id, value):
        response = self.session.patch('https://www.googleapis.com/upload/drive/v3/files/' + file_id,
            params={'uploadType': 'media'}, data=json.dumps(value).encode(),
            headers={'Content-Type': 'application/json'}, timeout=60)
        if not response.ok:
            try:
                error = response.json().get('error', {})
                reason = ', '.join(item.get('reason', '') for item in error.get('errors', []) if item.get('reason'))
                message = error.get('message', response.text)
            except (ValueError, AttributeError):
                reason, message = '', response.text
            detail = f"Drive write failed ({response.status_code})"
            if reason:
                detail += f" [{reason}]"
            if message:
                detail += f": {message[:500]}"
            raise RuntimeError(detail)

    def trash_legacy_backups(self):
        """Remove obsolete backup files left by earlier versions of the workflow."""
        response = self.session.get(API, params={
            'q': f"'{FOLDER}' in parents and name = 'filter-update-backup.json' and trashed = false",
            'fields': 'files(id,name,parents)', 'pageSize': 100}, timeout=30)
        if not response.ok:
            print(f"Warning: could not list obsolete backup files ({response.status_code}); continuing without backups.")
            return
        for item in response.json().get('files', []):
            backup_id = item.get('id')
            if item.get('name') != 'filter-update-backup.json' or item.get('parents') != [FOLDER] or not backup_id:
                raise ValueError('Unexpected legacy backup target; refusing to modify it')
            self.metadata(backup_id, 'filter-update-backup.json')
            trashed = self.session.patch(API + backup_id, json={'trashed': True},
                params={'fields': 'id,name,trashed'}, timeout=30)
            if not trashed.ok:
                print(f"Warning: could not trash obsolete backup {backup_id} ({trashed.status_code}); continuing without backups.")
                continue
            result = trashed.json()
            if result.get('id') != backup_id or result.get('trashed') is not True:
                print(f"Warning: Drive did not confirm trashing obsolete backup {backup_id}; continuing without backups.")

    def clear_old_revisions(self, file_id, expected_name='filter-update.json'):
        # Only the explicitly named delivery file in the dedicated folder is eligible.
        head = self.metadata(file_id, expected_name).get('headRevisionId')
        if not head:
            raise ValueError('Drive did not return a head revision; refusing revision cleanup')

        def list_revisions():
            token = None
            found = []
            while True:
                params = {'fields': 'nextPageToken,revisions(id,keepForever)', 'pageSize': 1000}
                if token:
                    params['pageToken'] = token
                response = self.session.get(API + file_id + '/revisions', params=params, timeout=30)
                response.raise_for_status()
                page = response.json()
                found.extend(page.get('revisions', []))
                token = page.get('nextPageToken')
                if not token:
                    return found

        revisions = list_revisions()
        ids = {item.get('id') for item in revisions}
        if head not in ids:
            raise RuntimeError('Drive revision listing did not include the current head; refusing cleanup')

        removed = 0
        for revision in revisions:
            revision_id = revision.get('id')
            if not revision_id or revision_id == head:
                continue
            # Drive requires old blob revisions to be Keep Forever before the
            # revisions.delete endpoint will permanently remove them.
            if not revision.get('keepForever'):
                pinned = self.session.patch(
                    API + file_id + '/revisions/' + revision_id,
                    json={'keepForever': True},
                    params={'fields': 'id,keepForever'}, timeout=30)
                pinned.raise_for_status()
                pin_result = pinned.json()
                if pin_result.get('id') != revision_id or pin_result.get('keepForever') is not True:
                    raise RuntimeError('Drive did not confirm Keep Forever before revision deletion')
            response = self.session.delete(API + file_id + '/revisions/' + revision_id, timeout=30)
            if not response.ok:
                try:
                    error = response.json().get('error', {})
                    reason = ', '.join(item.get('reason', '') for item in error.get('errors', []) if item.get('reason'))
                    message = error.get('message', response.text)
                except (ValueError, AttributeError):
                    reason, message = '', response.text
                detail = f"Drive revision delete failed ({response.status_code})"
                if reason:
                    detail += f" [{reason}]"
                if message:
                    detail += f": {message[:500]}"
                raise RuntimeError(detail)
            removed += 1

        remaining = list_revisions()
        remaining_ids = {item.get('id') for item in remaining}
        final_meta = self.metadata(file_id, expected_name)
        if final_meta.get('headRevisionId') != head or remaining_ids != {head}:
            raise RuntimeError(
                f'Drive revision cleanup verification failed: expected only head {head}; '
                f'found {sorted(str(item) for item in remaining_ids)}')
        print(f'Drive revision cleanup verified: {expected_name}; deleted={removed}; remaining=1')


def reclaim_delivery(drive, delivery_id):
    before = drive.metadata(delivery_id, 'filter-update.json')
    pending = drive.read(delivery_id)
    validate_delivery(pending)
    # Backups are no longer part of this workflow. Remove only obsolete backup
    # files with the exact legacy name inside the dedicated PoE folder.
    drive.trash_legacy_backups()
    # A consumed marker means acknowledgement was already verified. Keep only
    # its current head revision; retry pruning on every reconciliation run.
    if pending.get('status') == 'consumed':
        drive.clear_old_revisions(delivery_id, 'filter-update.json')
        return True

    pc = drive.read(PC)
    now = datetime.now(timezone.utc)
    # Never clear a newer delivery or an acknowledgement of different bytes.
    if pending.get('files') and acknowledgement_matches(pc, pending, now):
        modified = datetime.fromisoformat(before['modifiedTime'].replace('Z', '+00:00'))
        checked = datetime.fromisoformat(pc['checked_at'].replace('Z', '+00:00'))
        if modified > checked:
            raise ValueError('PC acknowledgement predates delivery')
        again = drive.metadata(delivery_id, 'filter-update.json')
        if again['version'] != before['version']:
            raise ValueError('Delivery changed during verification')
        # No rollback copy is retained. Mark the exact acknowledged bundle consumed,
        # then prune its older delivery revisions. A failed prune is retried later.
        drive.write(delivery_id, {'schema': 2, 'status': 'consumed', 'bundle_id': pending['bundle_id']})
        drive.clear_old_revisions(delivery_id, 'filter-update.json')
        return True
    return False


def sync(drive, delivery_id, archive):
    cloud = drive.metadata(CLOUD, 'cloud-status.json')
    drive.metadata(PC, 'pc-status.json')
    drive.metadata(delivery_id, 'filter-update.json')
    previous = drive.read(CLOUD)
    pending = drive.read(delivery_id)
    validate_delivery(pending)
    package, status = build(archive, previous=previous, installed_sound_sha256=SOUND_HASH)
    validate_delivery(package)
    status['file_hashes'] = {
        **{item['name']: item['sha256'] for item in package['files']},
        'coldplay.mp3': package['required_sound_sha256'],
    }
    now = datetime.now(timezone.utc)
    pc = drive.read(PC)
    reclaim_delivery(drive, delivery_id)
    pending = drive.read(delivery_id)
    if package['bundle_id'] != pending['bundle_id']:
        drive.write(delivery_id, package)
    elif pending.get('status') == 'consumed' and not acknowledgement_matches(pc, package, now):
        # Re-open delivery whenever the acknowledgement is stale or does not prove exact installed bytes.
        drive.write(delivery_id, package)
    pending = drive.read(delivery_id)
    # Keep only the current delivery head. The workflow deliberately retains no backup.
    if pending.get('status') != 'consumed':
        drive.clear_old_revisions(delivery_id, 'filter-update.json')
    status['delivery_cleanup_status'] = 'complete' if pending.get('status') == 'consumed' else 'pending'
    if status['delivery_cleanup_status'] == 'complete':
        status['delivery_cleanup_at'] = now.isoformat()
    if drive.metadata(CLOUD, 'cloud-status.json')['version'] != cloud['version']:
        raise ValueError('Cloud status changed during update')
    drive.write(CLOUD, status)
    print('PoE independent sync: source verified; delivery checked; no backup retained.')


def main():
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    delivery_id = os.environ.get('POE_DELIVERY_FILE_ID') or '1FSz6uQc-L-cg5EbcPCQGHfL_u1oaeCwd'
    if not re.fullmatch(r'[A-Za-z0-9_-]{10,100}', delivery_id) or delivery_id in (CLOUD, PC, FOLDER):
        raise ValueError('Invalid dedicated delivery ID')
    credentials = service_account.Credentials.from_service_account_info(
        json.loads(os.environ['WOW_DRIVE_SERVICE_ACCOUNT']), scopes=['https://www.googleapis.com/auth/drive'])
    drive = Drive(AuthorizedSession(credentials))
    # Validate the destination and report effective Drive capabilities without
    # exposing file contents or credentials.
    delivery_meta = drive.metadata(delivery_id, 'filter-update.json')
    capabilities = delivery_meta.get('capabilities', {})
    print('Drive delivery capabilities: ' + json.dumps({
        key: capabilities.get(key) for key in ('canEdit', 'canReadRevisions', 'canDownload')
    }, sort_keys=True))
    archive = download(Path('poe-download'))
    sync(drive, delivery_id, archive)


if __name__ == '__main__':
    main()
