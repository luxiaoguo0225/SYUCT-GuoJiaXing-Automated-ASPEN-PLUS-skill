"""Collect native Aspen V14 input and binding readback without running Aspen."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from read_binary_bindings import decode_export, read_tables


VALUE_LINE = re.compile(r"""^BPVAL\s+('[^']*'|"[^"]*"|\S+)\s+('[^']*'|"[^"]*"|\S+)\s+(.+)$""")


def input_sections(text):
    text = re.sub(r'[ \t]+&[ \t]*\r?\n[ \t]+', ' ', text)
    sections = []
    for line in text.splitlines():
        item = line.strip()
        if not item or item.startswith(';'):
            continue
        if not line[0].isspace():
            sections.append((item, []))
        elif sections:
            sections[-1][1].append(item)
    return sections


def expanded_readback(text):
    sections = input_sections(text)
    headers = {name.split()[0] for name, _ in sections}
    if not {'PROPERTIES', 'COMPONENTS'}.issubset(headers):
        raise ValueError('Aspen INP export lacks component or property method input')

    parameters = {}
    inputs = {}
    for name, lines in sections:
        if not name.startswith('PROP-DATA '):
            inputs.setdefault(name, []).append(lines)
            continue
        table = name.removeprefix('PROP-DATA ').strip("'\"")
        if table in parameters:
            raise ValueError(f'Duplicate property table in INP export: {table}')
        records = {}
        other_input = []
        for line in lines:
            match = VALUE_LINE.match(line)
            if match is None:
                other_input.append(line)
                continue
            first, second = (match[index].strip("'\"") for index in (1, 2))
            pair = f'{first} -> {second}'
            if pair in records:
                raise ValueError(f'Duplicate directional record in INP export: {table} {pair}')
            values = match[3].split()
            fields = {f'field_{index}': value for index, value in enumerate(values, 1)}
            if table == 'NRTL-1' and len(values) == 8:
                fields['TLOW'] = fields.pop('field_7')
                fields['THIGH'] = fields.pop('field_8')
            records[pair] = fields
        parameters[table] = {'table_input': other_input, 'records': records}
    return {'input_sections': inputs, 'expanded_parameters': parameters}


def capture_property_readback(app):
    # Export destinations are isolated and independent of the open archive.
    with TemporaryDirectory(prefix='aspen-readback-') as directory:
        native = Path(directory) / 'bindings.bkp'
        expanded = Path(directory) / 'expanded.inp'
        app.Export(1, str(native))
        app.Export(4, str(expanded))
        bkp_text = decode_export(native.read_bytes())
        if not re.match(r'\s*(?:MM|ASPEN)\s+"40\.', bkp_text):
            raise ValueError('Native readback is verified for Aspen Plus V14 (40.x) exports')
        if not re.search(r'\?\s+(?:%M\s+)?COMPONENTS\s+MAIN\s+\?', bkp_text):
            raise ValueError('Native BKP export lacks the component input section')
        bindings = read_tables(bkp_text)
        result = expanded_readback(decode_export(expanded.read_bytes()))

    for table in bindings.values():
        table['records'] = {
            f'{record["parameter"]}[{record["pair"][0]} -> {record["pair"][1]}]': record['fields']
            for record in table['records']
        }
    result['native_binary_tables'] = bindings
    return result
