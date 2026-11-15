"""Build one validated, versioned PC package from FilterBlade's official export."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import zipfile

LEVELS = (3, 4, 5)
FILE_NAMES = {3: "Strict.filter", 4: "Very Strict.filter", 5: "Uber Strict.filter"}
MAX_FILE = 5_000_000
SOUND = "coldplay.mp3"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def rules_hash(text):
    # FilterBlade rebuild timestamps alone do not require replacing a PC filter.
    rules = [line.split("#", 1)[0].strip() for line in text.splitlines()]
    return digest("\n".join(line for line in rules if line).encode())


def customize(data, level):
    if not 10_000 < len(data) <= MAX_FILE:
        raise ValueError("Unexpected filter size")
    text = data.decode("utf-8-sig").replace("\r\n", "\n")
    if not re.search(rf"(?m)^# TYPE:\s+{level}-", text):
        raise ValueError("Wrong strictness")
    match = re.search(r"(?m)^# VERSION:\s+(\S+)", text)
    if not match or "NeverSink" not in text or "<html" in text.lower():
        raise ValueError("Not a NeverSink export")
    if len(re.findall(r"(?m)^(?:Show|Hide)\b", text)) < 100:
        raise ValueError("Incomplete filter")
    blocks = re.split(r"\n(?=(?:Show|Hide|Minimal)\b)", text)
    patched = {"currency": 0, "divination": 0}
    divine = False
    for index, block in enumerate(blocks):
        header = block.splitlines()[0]
        group = next((name for name in patched if f"$type->{name}" in header), None)
        apex = "!apex_scurr" if group == "currency" else "!apex_sdiv"
        if group is None or not header.startswith("Show ") or apex not in header:
            continue
        if not re.search(r"(?m)^\s*Class == .*\"(?:Stackable Currency|Divination Cards|Delve Stackable Socketable Currency)\"", block):
            raise ValueError("Apex rule class changed; review required")
        updated, count = re.subn(r"(?m)^(\s*)PlayAlertSound(?:Positional)? 6(?: \d+)?[ \t]*$",
                                 rf'\1CustomAlertSound "{SOUND}" 300', block)
        if count != 1:
            raise ValueError("Apex sound scheme changed; review required")
        blocks[index] = updated
        patched[group] += 1
        divine |= group == "currency" and '"Divine Orb"' in block
    if not divine or not all(patched.values()):
        raise ValueError("Required currency/card apex rules not found")
    output = "\n".join(blocks).replace("\n", "\r\n").encode("utf-8")
    return output, match[1], patched


def build(archive, sound=None, previous=None, *, installed_sound_sha256=None):
    previous = previous or {}
    sound_data = Path(sound).read_bytes() if sound else None
    if sound_data is not None:
        if not 100 < len(sound_data) <= MAX_FILE:
            raise ValueError("Invalid sound file size")
        if not (sound_data.startswith(b"ID3") or sound_data[0] == 255):
            raise ValueError("Sound is not an MP3")
        audio_hash = digest(sound_data)
    else:
        if not isinstance(installed_sound_sha256, str) or not re.fullmatch(r"[a-f0-9]{64}", installed_sound_sha256):
            raise ValueError("A verified installed sound hash is required")
        audio_hash = installed_sound_sha256
    entries, fingerprints, versions, counts = [], {}, set(), {}
    with zipfile.ZipFile(archive) as zipped:
        for level in LEVELS:
            matches = [i for i in zipped.infolist() if re.fullmatch(
                rf"FilterBlade_{level}_[^/\\]+\.filter", i.filename)]
            if len(matches) != 1 or matches[0].file_size > MAX_FILE:
                raise ValueError("Missing, duplicate or oversized strictness export")
            data, version, patched = customize(zipped.read(matches[0]), level)
            versions.add(version)
            counts[str(level)] = patched
            fingerprints[str(level)] = rules_hash(data.decode())
            entries.append({"name": FILE_NAMES[level], "sha256": digest(data),
                            "content_base64": base64.b64encode(data).decode()})
    if len(versions) != 1:
        raise ValueError("Mixed source versions")
    version = versions.pop()
    bundle_id = digest(json.dumps([fingerprints, audio_hash, FILE_NAMES], sort_keys=True).encode())
    if sound_data is not None:
        entries.append({"name": SOUND, "sha256": audio_hash,
                        "content_base64": base64.b64encode(sound_data).decode()})
    stamp = datetime.now(timezone.utc).isoformat()
    package = {"schema": 1 if sound_data is not None else 2, "source": "FilterBlade PoE1 Softcore economy",
               "source_version": version, "built_at": stamp,
               "bundle_id": bundle_id, "files": entries}
    if sound_data is None:
        package["required_sound_sha256"] = audio_hash
    status = {"schema": 1, "status": "ok", "checked_at": stamp,
              "source_version": version, "previous_source_version": previous.get("source_version"),
              "bundle_id": bundle_id, "rules_hashes": fingerprints, "sound_sha256": audio_hash,
              "patched_rules": counts,
              "changed": previous.get("bundle_id") != bundle_id,
              "changed_levels": [n for n in LEVELS if previous.get("rules_hashes", {}).get(str(n)) != fingerprints[str(n)]]}
    return package, status


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sound", type=Path, required=True)
    parser.add_argument("--previous-status", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    previous = json.loads(args.previous_status.read_text()) if args.previous_status else None
    package, status = build(args.archive, args.sound, previous)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "filters-package.json").write_text(json.dumps(package), encoding="utf-8")
    (args.output / "cloud-status.json").write_text(json.dumps(status), encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False))


if __name__ == "__main__":
    main()
