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

    def find_previous_backup(self):
        response = self.session.get(API, params={
            'q': f"'{FOLDER}' in parents and name = 'filter-update-backup.json' and trashed = false",
            'fields': 'files(id,name,parents)', 'pageSize': 10}, timeout=30)
        response.raise_for_status()
        matches = response.json().get('files', [])
        if len(matches) > 1:
            raise ValueError('Duplicate PoE backup files; refusing unsafe rotation')
        if not matches:
            return None
        backup_id = matches[0].get('id')
        self.metadata(backup_id, 'filter-update-backup.json')
        return backup_id

    def write_previous_backup(self, package):
        """Write the last acknowledged package and prune older backup revisions."""
        validate_delivery(package)
        if package.get('status') == 'consumed':
            raise ValueError('Cannot back up a consumed marker')
        backup_id = self.find_previous_backup()
        if not backup_id:
            response = self.session.post(API, json={
                'name': 'filter-update-backup.json',
                'mimeType': 'application/json',
                'parents': [FOLDER],
            }, params={'fields': 'id,name,parents'}, timeout=30)
            response.raise_for_status()
            created = response.json()
            if created.get('name') != 'filter-update-backup.json' or created.get('parents') != [FOLDER]:
                raise ValueError('Drive created an unexpected backup target')
            backup_id = created['id']
            self.metadata(backup_id, 'filter-update-backup.json')
        self.write(backup_id, package)
        # A cleanup failure is fatal to reclamation; the delivery is not consumed.
        self.clear_old_revisions(backup_id, 'filter-update-backup.json')
        return backup_id

    def recover_previous_delivery(self, file_id, expected_bundle_id):
        """Recover the package immediately preceding a consumed marker, if Drive retained it."""
        head = self.metadata(file_id, 'filter-update.json')['headRevisionId']
        token = None
        revisions = []
        while True:
            params = {'fields': 'nextPageToken,revisions(id,modifiedTime,keepForever)', 'pageSize': 1000}
            if token:
                params['pageToken'] = token
            response = self.session.get(API + file_id + '/revisions', params=params, timeout=30)
            response.raise_for_status()
            page = response.json()
            revisions.extend(page.get('revisions', []))
            token = page.get('nextPageToken')
            if not token:
                break
        revisions = sorted(
            (item for item in revisions if item.get('id') != head),
            key=lambda item: item.get('modifiedTime', ''),
            reverse=True,
        )
        for revision in revisions:
            revision_id = revision['id']
            marked_here = not revision.get('keepForever', False)
            if marked_here:
                response = self.session.patch(
                    API + file_id + '/revisions/' + revision_id,
                    json={'keepForever': True},
                    params={'fields': 'id,keepForever'},
                    timeout=30,
                )
                response.raise_for_status()
            try:
                response = self.session.get(
                    API + file_id + '/revisions/' + revision_id,
                    params={'alt': 'media'},
                    timeout=30,
                )
                response.raise_for_status()
                package = json.loads(response.content.decode('utf-8-sig'))
                validate_delivery(package)
                if package.get('status') != 'consumed' and package.get('bundle_id') == expected_bundle_id:
                    return package
            except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
                pass
            if marked_here:
                response = self.session.patch(
                    API + file_id + '/revisions/' + revision_id,
                    json={'keepForever': False},
                    params={'fields': 'id,keepForever'},
                    timeout=30,
                )
                response.raise_for_status()
        raise ValueError('No retained delivery revision matches the consumed bundle; refusing to invent a backup')

    def clear_old_revisions(self, file_id, expected_name='filter-update.json'):
        # Only the two explicitly named PoE files in the dedicated folder are eligible.
        head = self.metadata(file_id, expected_name)['headRevisionId']
        token = None
        revisions = []
        while True:
            params = {'fields': 'nextPageToken,revisions(id)', 'pageSize': 1000}
            if token:
                params['pageToken'] = token
            response = self.session.get(API + file_id + '/revisions', params=params, timeout=30)
            response.raise_for_status()
            page = response.json()
            revisions.extend(page.get('revisions', []))
            token = page.get('nextPageToken')
            if not token:
                break
        for revision in revisions:
            if revision['id'] != head:
                response = self.session.delete(API + file_id + '/revisions/' + revision['id'], timeout=30)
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


def reclaim_delivery(drive, delivery_id):
    before = drive.metadata(delivery_id, 'filter-update.json')
    pending = drive.read(delivery_id)
    validate_delivery(pending)
    # A consumed marker means acknowledgement was already verified. Retry both
    # revision-pruning steps before reporting completion.
    if pending.get('status') == 'consumed':
        backup_id = drive.find_previous_backup()
        if not backup_id:
            # Older deployments could have written the consumed marker before
            # creating the fixed backup file. Recover only an exact matching
            # package from Drive's immediately preceding revision history.
            recovered = drive.recover_previous_delivery(delivery_id, pending['bundle_id'])
            drive.write_previous_backup(recovered)
            backup_id = drive.find_previous_backup()
            if not backup_id:
                raise ValueError('Recovered package was not persisted to the rollback backup')
        else:
            drive.clear_old_revisions(backup_id, 'filter-update-backup.json')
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
        # First preserve the exact acknowledged package and prune older backup
        # revisions. If this fails, the delivery remains pending and is not consumed.
        drive.write_previous_backup(pending)
        drive.write(delivery_id, {'schema': 2, 'status': 'consumed', 'bundle_id': pending['bundle_id']})
        # Prune delivery history only after the rollback package is safely stored.
        # If this fails, the consumed marker remains and the next reconcile retries.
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
    # The rollback package now holds the last acknowledged version, so the
    # delivery file only needs its current head, whether pending or consumed.
    if pending.get('status') != 'consumed':
        drive.clear_old_revisions(delivery_id, 'filter-update.json')
    status['delivery_cleanup_status'] = 'complete' if pending.get('status') == 'consumed' else 'pending'
    if status['delivery_cleanup_status'] == 'complete':
        status['delivery_cleanup_at'] = now.isoformat()
    if drive.metadata(CLOUD, 'cloud-status.json')['version'] != cloud['version']:
        raise ValueError('Cloud status changed during update')
    drive.write(CLOUD, status)
    # Keep Drive-managed version history as the rollback copy.
    print('PoE independent sync: source verified; delivery checked; Drive history retained.')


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
    backup_id = drive.find_previous_backup()
    if backup_id:
        backup_meta = drive.metadata(backup_id, 'filter-update-backup.json')
        print('Drive backup capabilities: ' + json.dumps({
            key: backup_meta.get('capabilities', {}).get(key)
            for key in ('canEdit', 'canReadRevisions', 'canDownload')
        }, sort_keys=True))
    archive = download(Path('poe-download'))
    sync(drive, delivery_id, archive)


if __name__ == '__main__':
    main()
