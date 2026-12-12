"""Read binary binding markers from a text BKP exported by Aspen Plus V14."""

import argparse
import hashlib
import json
import re
from pathlib import Path


TOKEN = r'"[^"]*"|[^\s\\?;/()=]+'
TABLE = re.compile(
    rf'\?\s+PROPERTIES\s+PARAMETERS\s+BINARY\s+(?P<form>{TOKEN})\s+'
    rf'(?P<name>{TOKEN})\s+\?(?P<body>.*?)(?=\\\s+\?|\Z)',
    re.DOTALL | re.IGNORECASE,
)
PAIR = re.compile(
    rf'(?:\bBPVAL\s+|/\s*)PARAMNAME2\s*=\s*(?P<parameter>{TOKEN})\s+'
    rf'CID1\s*=\s*(?P<first>{TOKEN})\s+CID2\s*=\s*(?P<second>{TOKEN})',
    re.IGNORECASE,
)
BANKS = re.compile(r'\bBDBANK\s*=\s*\(([^)]*)\)', re.IGNORECASE)
FIELD = re.compile(rf'(?<![\w-])(VALUE|VAL\d+)\s*=\s*({TOKEN})', re.IGNORECASE)


def unquote(token):
    return token[1:-1] if token.startswith('"') else token


def classify(marker, enabled_banks):
    if not marker.strip():
        return 'blank'
    if marker.startswith('0$') or marker.upper() == 'USER':
        return 'user'
    if marker in enabled_banks:
        return 'enabled_bank_label'
    return 'unrecognized'


def read_tables(text):
    tables = {}
    for table in TABLE.finditer(text):
        name = unquote(table['name'])
        if name in tables:
            raise ValueError(f'Duplicate native table: {name}')
        body = table['body']
        pairs = list(PAIR.finditer(body))
        header_end = pairs[0].start() if pairs else len(body)
        banks = BANKS.search(body, endpos=header_end)
        enabled = re.findall(r'"([^"]*)"', banks[1]) if banks else []
        records = {}
        for index, pair in enumerate(pairs):
            end = pairs[index + 1].start() if index + 1 < len(pairs) else len(body)
            identity = tuple(unquote(pair[key]) for key in ('parameter', 'first', 'second'))
            if identity in records:
                raise ValueError(f'Duplicate binary record in {name}: {identity}')
            fields = {}
            for field, token in FIELD.findall(body, pair.end(), end):
                key = field.upper()
                if key in fields:
                    raise ValueError(f'Duplicate field in {name} {identity}: {key}')
                marker = unquote(token)
                fields[key] = {'marker': marker, 'kind': classify(marker, enabled)}
            records[identity] = {
                'parameter': identity[0], 'pair': list(identity[1:]), 'fields': fields
            }
        tables[name] = {
            'form': unquote(table['form']),
            'enabled_banks_in_order': enabled,
            'records': [records[key] for key in sorted(records)],
        }
    return tables


def decode_export(data):
    if b'\x00' in data:
        raise ValueError('Aspen export is not in a supported text encoding.')
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('gb18030')


def read_bkp(path):
    if path.suffix.lower() != '.bkp':
        raise ValueError('Use a native text BKP export for binding evidence.')
    data = path.read_bytes()
    tables = read_tables(decode_export(data))
    if not tables:
        raise ValueError('No supported binary table headers found. Check the COM tree and export format.')
    return {'path': str(path.resolve()), 'sha256': hashlib.sha256(data).hexdigest(), 'tables': tables}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bkp', type=Path)
    parser.add_argument('--reopened-bkp', type=Path)
    args = parser.parse_args()
    try:
        before = read_bkp(args.bkp)
        report = {'saved': before}
        if args.reopened_bkp:
            if args.bkp.samefile(args.reopened_bkp):
                raise ValueError('Provide a separate BKP export from the reopened session.')
            after = read_bkp(args.reopened_bkp)
            report['reopened'] = after
            left, right = before['tables'], after['tables']
            report['different_tables'] = [
                name for name in sorted(left.keys() | right.keys())
                if left.get(name) != right.get(name)
            ]
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    report['scope'] = 'Recognized native binary binding markers only'
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
