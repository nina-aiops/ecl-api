'''
Prints the structure of ECL XML responses: element names, attribute names
and how often they occur. Every value (text, attribute values, form
field names, categories) is removed, so no e-log content is printed.

    export ECL_USER=... ECL_PASSWORD=...
    python examples/xml_structure.py
'''
import os
import xml.etree.ElementTree as ET
from collections import Counter

from ecl_api import ECL


def walk(elem, path, counts):
    '''Counts each element path and its attribute names'''
    here = f'{path}/{elem.tag}'
    attrs = ','.join(sorted(elem.attrib))
    has_text = bool(elem.text and elem.text.strip())
    counts[(here, attrs, has_text)] += 1
    for child in elem:
        walk(child, here, counts)


def show(title, text):
    '''Prints the structure of one response'''
    counts = Counter()
    walk(ET.fromstring(text), '', counts)
    print(f'== {title}')
    for (path, attrs, has_text), n in sorted(counts.items()):
        print(f'{n:5d}  {path}  attrs=[{attrs}]{"  (has text)" if has_text else ""}')


def main():
    '''Shows the structure of a search and a get response'''
    ecl = ECL(url=os.environ.get('ECL_URL', 'https://dbweb9.fnal.gov:8443/ECL/sbnd/E'),
              user=os.environ['ECL_USER'], password=os.environ['ECL_PASSWORD'])
    search = ecl.search(after='7days', limit=50)
    show('xml_search (last 7 days, up to 50 entries)', search)
    first = ET.fromstring(search).find('./entry')
    if first is not None and 'id' in first.attrib:
        show('xml_get (one entry)', ecl.get_entry(first.attrib['id']))


if __name__ == '__main__':
    main()
