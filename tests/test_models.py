'''
Tests for parsing ECL responses. The XML follows the structure returned by
the ECL server; all values are made up.
'''
from datetime import datetime

from ecl_api import html_to_text, parse_entry, parse_search

SEARCH_XML = '''<?xml version="1.0" encoding="UTF-8"?>
<entry_list ids_only="no">
  <entry id="101" author="alice" category="Shift" form="default" formatted="formatted"
         html="yes" timestamp="07/23/2024 19:39:58" files="0" images="2">
    <text-html>&lt;b&gt;Beam&lt;/b&gt; off&lt;br&gt;Cryo &amp;amp; HV OK&lt;p&gt;Done&lt;/p&gt;</text-html>
  </entry>
  <entry id="102" author="bob" category="DAQ" form="Run start" formatted="no"
         html="no" timestamp="07/23/2024 20:00:00" files="1" images="0"/>
</entry_list>
'''

GET_XML = '''<?xml version="1.0" encoding="UTF-8"?>
<entry author="alice" category="Shift" formatted="formatted" private="no"
       timestamp="07/23/2024 19:39:58">
  <form name="Shift checklist">
    <field name="text">&lt;i&gt;All good&lt;/i&gt;</field>
    <field name="Run number">12345</field>
    <field name="Empty"></field>
  </form>
  <attachment type="image" index="1" filename="plot.png" caption="HV" refname="r1"
              full_url="https://ecl.example/ECL/test/E/plot.png"
              preview_url="p" thumbnail_url="t"/>
  <attachment type="file" index="2" filename="log.txt" caption="" refname="r2"
              full_url="https://ecl.example/ECL/test/E/log.txt"
              preview_url="" thumbnail_url=""/>
</entry>
'''


def test_parse_search():
    '''Attributes and the rendered text are extracted'''
    entries = parse_search(SEARCH_XML)
    assert [e.id for e in entries] == [101, 102]
    first = entries[0]
    assert (first.author, first.category, first.form) == ('alice', 'Shift', 'default')
    assert first.text == 'Beam off\nCryo & HV OK\nDone'
    assert (first.n_files, first.n_images) == (0, 2)
    assert first.time == datetime(2024, 7, 23, 19, 39, 58)
    assert entries[1].text == ''


def test_parse_entry():
    '''Form fields and attachments are extracted; the ID comes from the request'''
    entry = parse_entry(GET_XML, entry_id='101')
    assert entry.id == 101
    assert entry.form == 'Shift checklist'
    assert entry.text == 'All good'
    assert entry.fields['Run number'] == '12345'
    assert entry.field_text() == 'Run number: 12345'
    assert [(a.type, a.filename, a.caption) for a in entry.attachments] == [
        ('image', 'plot.png', 'HV'), ('file', 'log.txt', '')]
    assert entry.attachments[0].url.endswith('/plot.png')


def test_unknown_timestamp_format_is_kept():
    '''An unrecognized timestamp does not fail; the raw string is kept'''
    entry = parse_entry('<entry timestamp="sometime"/>', entry_id=1)
    assert entry.timestamp == 'sometime'
    assert entry.time is None


def test_html_to_text():
    '''Scripts are dropped, table cells separated, whitespace collapsed'''
    text = html_to_text('<script>x()</script><table><tr><td>a</td><td>b</td></tr>'
                        '<tr><td>c</td></tr></table>  lots   of\n\n space')
    assert text == 'a b\nc\nlots of\nspace'
    assert html_to_text(None) == ''
