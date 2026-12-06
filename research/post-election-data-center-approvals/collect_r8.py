"""Capture public TCEQ requests and their raw responses for coverage review."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
from urllib.parse import urlsplit


def fetch(output, request):
    key, url = request['id'], request['url']
    if not key.replace('-', '').replace('_', '').isalnum() or not url.startswith('https://'):
        raise ValueError(request)
    host = urlsplit(url).hostname or ''
    if not (host.endswith('.tceq.texas.gov') or host.endswith('.tceq.com') or host=='data.texas.gov'):
        raise ValueError(host)
    body = output / f'{key}.body'
    body.unlink(missing_ok=True)
    cmd = ['curl','--silent','--show-error','--max-time','15','--output',str(body),
           '--write-out','%{http_code}\t%{content_type}\t%{size_download}',url]
    if 'fields' in request:
        for name, value in request['fields'].items():
            cmd.extend(['--data-urlencode',f'{name}={value}'])
    process = subprocess.run(cmd,capture_output=True,text=True,check=False)
    code, content_type, size = process.stdout.split('\t')
    return {**request,'http':int(code) or None,'curl_exit':process.returncode,'content_type':content_type,
            'bytes':int(size),'body':body.name if body.exists() else None,
            'sha256':hashlib.sha256(body.read_bytes()).hexdigest() if body.exists() else None,
            'error':process.stderr.strip(),'official_total':None,'parsed_decisions':None,
            'coverage_complete':False}


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('requests',type=Path)
    cli.add_argument('output',type=Path)
    args=cli.parse_args()
    requests=json.loads(args.requests.read_text())
    if len({item['id'] for item in requests})!=len(requests):
        raise ValueError('Duplicate request IDs')
    args.output.mkdir(parents=True,exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as executor:
        results=list(executor.map(lambda item:fetch(args.output,item),requests))
    (args.output/'manifest.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
    for r in results:
        print(r['id'],r['http'],r['bytes'],r['error'])


if __name__=='__main__':
    main()
