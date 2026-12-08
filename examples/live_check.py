'''
Live check against a real ECL server.

Run this yourself; it never prints e-log content, only pass/fail and counts.
Credentials are read from the environment:

    export ECL_URL='https://dbweb9.fnal.gov:8443/ECL/sbnd/E'   # optional
    export ECL_USER=...
    export ECL_PASSWORD=...
    python examples/live_check.py
'''
import os
import xml.etree.ElementTree as ET

from ecl_api import ECL


def check(name, func):
    '''Runs func and prints only PASS/FAIL and a short, content-free summary.'''
    try:
        summary = func()
        print(f'PASS {name}: {summary}')
    except Exception as e:  # pylint: disable=broad-exception-caught
        print(f'FAIL {name}: {type(e).__name__}')


def count_entries(text):
    '''Number of entries in an XML response.'''
    return len(ET.fromstring(text).findall('./entry'))


def main():
    '''Runs the live checks.'''
    ecl = ECL(url=os.environ.get('ECL_URL', 'https://dbweb9.fnal.gov:8443/ECL/sbnd/E'),
              user=os.environ['ECL_USER'], password=os.environ['ECL_PASSWORD'])
    print('Server:', ecl.url)

    check('search last 3', lambda: f'{count_entries(ecl.search(limit=3))} entries')
    check('search category with space',
          lambda: f"{count_entries(ecl.search(category='Purity Monitors', limit=3))} entries")
    check('search old-style plus',
          lambda: f"{count_entries(ecl.search(category='Purity+Monitors', limit=3))} entries")
    check('search words with space',
          lambda: f"{count_entries(ecl.search(words='run start', limit=3))} entries")
    check('search substring with special chars',
          lambda: f"{count_entries(ecl.search(substring='a&b #c', after='30days', limit=3))}"
                  " entries")
    check('search date range',
          lambda: str(count_entries(ecl.search(after='2025-01-01 00:00:00',
                                               before='2025-01-02 00:00:00', limit=3)))
                  + ' entries')

    def first_entry():
        entry_id = ecl.search_entries(limit=1)[0].id
        entry = ecl.fetch_entry(entry_id)
        return (f'id parsed: {entry.id is not None}, time parsed: {entry.time is not None}, '
                f'{len(entry.fields)} fields, {len(entry.attachments)} attachments')
    check('get entry', first_entry)

    def parsed_search():
        entries = ecl.search_entries(after='7days', limit=20)
        return (f'{len(entries)} entries, {sum(e.time is not None for e in entries)} with time '
                f'parsed, {sum(bool(e.text) for e in entries)} with text')
    check('parsed search', parsed_search)


if __name__ == '__main__':
    main()
