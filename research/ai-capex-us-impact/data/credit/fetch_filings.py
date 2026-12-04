"""Fetch disclosed primary EDGAR documents. No estimated values are fetched."""
from pathlib import Path
from csv import DictWriter
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, urlopen
import time
import hashlib

ROOT = Path(__file__).resolve().parent
RAW = ROOT / 'raw'
FILINGS = (
    ('CoreWeave_2026Q3.htm','1769628','0001769628-26-000465','crwv-20260930.htm'),
    ('CoreWeave_2026Q2.htm','1769628','0001769628-26-000366','crwv-20260630.htm'),
    ('CoreWeave_2026Q1.htm','1769628','0001769628-26-000222','crwv-20260331.htm'),
    ('TeraWulf_2026Q1.htm','1083301','0001083301-26-000092','wulf-20260331.htm'),
    ('TeraWulf_2026Q2.htm','1083301','0001083301-26-000166','wulf-20260630.htm'),
    ('Oracle_2026FY.htm','1341439','0001193125-26-277521','orcl-20260531.htm'),
    ('Oracle_2026Nov_8K.htm','1341439','0001193125-26-447507','d131790d8k.htm'),
    ('TeraWulf_2026Q3.htm','1083301','0001628280-26-071671','wulf-20260930.htm'),
    ('Google_Wulf_CB34_2025.htm','1083301','0001104659-25-078084','tm2523008d2_8k.htm'),
    ('Google_Wulf_CB5_2025.htm','1083301','0001104659-25-079463','tm2523651d3_ex99-1.htm'),
    ('Google_Wulf_Abernathy_2025.htm','1083301','0001104659-25-102858','tm2529509d1_8k.htm'),
    ('Alphabet_2026Q1.htm','1652044','0001652044-26-000048','goog-20260331.htm'),
    ('Alphabet_2026Q2.htm','1652044','0001652044-26-000071','goog-20260630.htm'),
    ('Amazon_2026Q1.htm','1018724','0001018724-26-000014','amzn-20260331.htm'),
    ('Amazon_2026Q2.htm','1018724','0001018724-26-000026','amzn-20260630.htm'),
    ('Meta_2026Q1.htm','1326801','0001628280-26-028526','meta-20260331.htm'),
    ('Meta_2026Q2.htm','1326801','0001628280-26-050705','meta-20260630.htm'),
    ('Alphabet_2026Q3.htm','1652044','0001652044-26-000084','goog-20260930.htm'),
    ('Amazon_2026Q3.htm','1018724','0001018724-26-000040','amzn-20260930.htm'),
    ('Meta_2026Q3.htm','1326801','0001628280-26-066773','meta-20260930.htm'),
    ('Microsoft_2026Q3.htm','789019','0001193125-26-436133','msft-20260930.htm'),
    ('Oracle_2026Q3_bucket.htm','1341439','0001193125-26-389274','orcl-20260831.htm'),
)
def fetch(filing):
    name, cik, accession, document = filing
    url = f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace("-", "")}/{document}'
    target = RAW / name
    if not target.exists():
        response = Request(url, headers={'User-Agent': 'Macroeconomic research research@example.com'})
        with urlopen(response, timeout=30) as stream:
            target.write_bytes(stream.read())
        time.sleep(.25)
    body = target.read_bytes()
    return {'file': name, 'cik': cik, 'accession': accession,
            'url': url, 'sha256': hashlib.sha256(body).hexdigest()}

if __name__ == '__main__':
    RAW.mkdir(exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(fetch, FILINGS))
    with (ROOT / 'filings_raw_manifest.csv').open('w', newline='') as stream:
        out = DictWriter(stream, fieldnames=records[0])
        out.writeheader()
        out.writerows(records)
