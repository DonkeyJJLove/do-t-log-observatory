"""Obtain raw histories from the original public source, verifying manifest pins."""
from pathlib import Path
import hashlib, json, urllib.request
m=json.loads(Path('source-manifest.json').read_text())
root=Path('external');root.mkdir(exist_ok=True)
for meta in m['labels']:
    url=f"https://raw.githubusercontent.com/anishathalye/porcupine/{m['commit']}/test_data/jepsen/{meta['name']}"
    data=urllib.request.urlopen(url,timeout=30).read()
    assert hashlib.sha256(data).hexdigest()==meta['sha256']
    assert hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==meta['blob']
    (root/meta['name']).write_bytes(data)
print(len(m['labels']),'verified histories')
