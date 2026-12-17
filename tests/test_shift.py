'''
Tests for reading the shift from the start-of-shift checklist. The XML
follows the structure returned by the ECL server; names, phone numbers and
other values are made up.
'''
from ecl_api import parse_entry, parse_search
from ecl_api.shift import is_checklist, latest_checklist, parse_checklist, parse_on_call

# The on-call field as stored: tab-separated columns, rows separated by
# "\n<br/>", HTML-escaped inside the XML. The last row is cut short.
ON_CALL = ('Ada \tLovelace \tLAB A \t+1 555 0100 \tExpert 1 \tSlow Controls '
           '\t2026-01-05 00:00:00 \t2026-01-11 23:59:00\n<br/>'
           'Alan \tTuring \tUNIV B \t5550101 \tWeekday Swing \tControl Room '
           '\t2026-01-05 16:00:00 \t2026-01-08 23:59:00\n<br/>'
           'Grace \tHopper \tUNIV C \t+44 555 0102 \tExpert 2 \tDAQ & Trigger \t2026-01-0')

CHECKLIST_XML = f'''<?xml version="1.0" encoding="UTF-8"?>
<entry author="alovelace" category="Shift" formatted="no" private="no"
       timestamp="01/06/2026 07:50:00">
  <form name="Start of Shift Checklist - v4">
    <field name="Shifter name">Ada Lovelace</field>
    <field name="Shifter location">No</field>
    <field name="Shifter remote location">Somewhere</field>
    <field name="Shifter contact phone number">+1 555 0199</field>
    <field name="Type of shift">Day (8am - 4pm CT)</field>
    <field name="On-call experts">{ON_CALL.replace('&', '&amp;').replace('<', '&lt;')}</field>
    <field name="Run Coordinator">Alan Turing ,  Grace Hopper</field>
    <field name="Shadow shifter name"></field>
  </form>
</entry>
'''

SEARCH_XML = '''<?xml version="1.0" encoding="UTF-8"?>
<entry_list ids_only="no">
  <entry id="303" author="x" category="Shift" form="Beam Checklist - v3.2"
         timestamp="01/06/2026 09:00:00" html="no" formatted="no" files="0" images="0"/>
  <entry id="302" author="alovelace" category="Shift" form="Start of Shift Checklist - v4"
         timestamp="01/06/2026 07:50:00" html="no" formatted="no" files="0" images="0"/>
  <entry id="301" author="aturing" category="Shift" form="start of shift checklist - v3"
         timestamp="01/05/2026 23:50:00" html="no" formatted="no" files="0" images="0"/>
</entry_list>
'''


class FakeECL:
    '''Serves the synthetic search and checklist; records the calls'''

    def __init__(self, search_xml=SEARCH_XML):
        self.search_xml = search_xml
        self.search_kwargs = None
        self.fetched = []

    def search_entries(self, **kwargs):
        '''Fake search'''
        self.search_kwargs = kwargs
        return parse_search(self.search_xml)

    def fetch_entry(self, entry_id):
        '''Fake get'''
        self.fetched.append(entry_id)
        return parse_entry(CHECKLIST_XML, entry_id=entry_id)

    @staticmethod
    def entry_url(entry_id):
        '''Fake link'''
        return f'https://ecl.example/show?e={entry_id}'


def test_parse_on_call():
    '''Rows and columns are split; a cut row is marked incomplete'''
    rows = parse_on_call(ON_CALL)
    assert len(rows) == 3
    assert rows[0].name == 'Ada Lovelace'
    assert rows[0].institution == 'LAB A'
    assert rows[0].phone == '+1 555 0100'
    assert rows[0].role == 'Expert 1'
    assert rows[0].area == 'Slow Controls'
    assert rows[0].start == '2026-01-05 00:00:00'
    assert rows[0].end == '2026-01-11 23:59:00'
    assert rows[0].complete
    assert rows[1].area == 'Control Room'
    assert rows[2].area == 'DAQ & Trigger'
    assert rows[2].start == '2026-01-0'
    assert rows[2].end == ''
    assert not rows[2].complete


def test_parse_on_call_empty_and_untabbed():
    '''Empty input gives no rows; text without tabs is kept as the name'''
    assert not parse_on_call('')
    rows = parse_on_call('Call the run coordinator')
    assert rows[0].name == 'Call the run coordinator'
    assert not rows[0].complete


def test_parse_checklist():
    '''Fields are read from the checklist entry'''
    info = parse_checklist(parse_entry(CHECKLIST_XML, entry_id=302))
    assert info.shifter == 'Ada Lovelace'
    assert info.shift_type == 'Day (8am - 4pm CT)'
    assert info.on_site == 'No'
    assert info.remote_location == 'Somewhere'
    assert info.shadow == ''
    assert info.run_coordinators == ['Alan Turing', 'Grace Hopper']
    assert [r.name for r in info.on_call] == ['Ada Lovelace', 'Alan Turing', 'Grace Hopper']
    assert info.on_call[2].area == 'DAQ & Trigger'


def test_is_checklist_ignores_version_and_case():
    '''Any version of the form matches, other forms do not'''
    entries = parse_search(SEARCH_XML)
    assert [is_checklist(e) for e in entries] == [False, True, True]


def test_latest_checklist_picks_newest():
    '''The newest checklist is fetched, not other forms'''
    fake = FakeECL()
    info = latest_checklist(fake, after='1days')
    assert fake.search_kwargs['category'] == 'Shift'
    assert fake.search_kwargs['after'] == '1days'
    assert fake.fetched == [302]
    assert info.entry.id == 302
    assert info.shifter == 'Ada Lovelace'


def test_latest_checklist_none():
    '''None when no checklist was posted'''
    fake = FakeECL(search_xml='<entry_list ids_only="no"/>')
    assert latest_checklist(fake) is None
    assert not fake.fetched
