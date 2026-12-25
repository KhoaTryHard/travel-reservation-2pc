"""Package committed files only, then optionally smoke-test the extracted demo."""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from travel2pc.lifecycle.manager import server_python


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    subprocess.run(['git', 'diff', '--exit-code', 'HEAD', '--'], cwd=ROOT, check=True)
    sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    out = ROOT / 'output'
    out.mkdir(exist_ok=True)
    archive = out / f'travel-reservation-2pc-{sha[:12]}.zip'
    prefix = 'travel-reservation-2pc/'
    subprocess.run(['git', 'archive', '--format=zip', '--prefix=' + prefix,
                    '--output=' + str(archive), sha], cwd=ROOT, check=True)
    verified = False
    if args.verify:
        with tempfile.TemporaryDirectory(prefix='htpt-package-') as temp:
            with zipfile.ZipFile(archive) as packed:
                packed.extractall(temp)
            extracted = Path(temp) / 'travel-reservation-2pc'
            result = subprocess.run([server_python(), 'demo_team.py', '--base-port', '19400',
                                     '--port', '19480'], cwd=extracted, capture_output=True,
                                    encoding='utf-8', timeout=120)
            (out / 'package-smoke.log').write_text(result.stdout + result.stderr, encoding='utf-8')
            result.check_returncode()
            verified = True
    manifest = {'commit': sha, 'archive': archive.name,
                'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
                'extracted_demo_verified': verified}
    (out / 'release-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(manifest, indent=2))


if __name__ == '__main__':
    main()
