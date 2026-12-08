'''
Offline tests for ECLEntry
'''
import base64
import xml.etree.ElementTree as ET

from ecl_api import ECLEntry


def parse(entry):
    '''Returns the entry as a parsed XML element'''
    return ET.fromstring(entry.show())


def test_basic_entry():
    '''Category, flags, text and tags end up in the XML'''
    entry = ECLEntry(category='Shift', tags=('A', 'B'), text='hello',
                     preformatted=True, private=True, related_entry=42)
    root = parse(entry)
    assert root.attrib == {'category': 'Shift', 'formatted': 'no',
                           'private': 'yes', 'related': '42'}
    assert root.find("./form[@name='default']/field[@name='text']").text == 'hello'
    assert [t.attrib['name'] for t in root.findall('./tag')] == ['A', 'B']


def test_form_values_are_converted_to_str():
    '''Non-string form values used to fail to serialize'''
    entry = ECLEntry(category='Shift', formname='Checklist')
    entry.set_form_elements({'Run number': 123, 'Ok': True})
    root = parse(entry)
    assert root.find("./form/field[@name='Run number']").text == '123'
    assert root.find("./form/field[@name='Ok']").text == 'True'


def test_attachment_from_file(tmp_path):
    '''File attachments used to be sent as the text "b'...'"'''
    path = tmp_path / 'notes.txt'
    path.write_bytes(b'hello')
    entry = ECLEntry(category='Shift')
    entry.add_attachment(name='notes', filename=str(path))
    att = parse(entry).find('./attachment')
    assert att.attrib == {'type': 'file', 'name': 'notes', 'filename': 'notes.txt'}
    assert base64.b64decode(att.text) == b'hello'


def test_attachment_from_bytes():
    '''Passing bytes directly used to raise TypeError on show()'''
    entry = ECLEntry(category='Shift')
    entry.add_attachment(name='a', filename='/some/dir/a.bin', data=b'\x00\x01')
    entry.add_image(name='img', filename='plot.png', image=b'png', caption='cap')
    atts = parse(entry).findall('./attachment')
    assert base64.b64decode(atts[0].text) == b'\x00\x01'
    assert atts[0].attrib['filename'] == 'a.bin'
    assert atts[1].attrib['caption'] == 'cap'
    assert base64.b64decode(atts[1].text) == b'png'


def test_image_from_file(tmp_path):
    '''Images are read from disk when no bytes are given'''
    path = tmp_path / 'plot.png'
    path.write_bytes(b'\x89PNG')
    entry = ECLEntry(category='Shift')
    entry.add_image(name='plot', filename=str(path))
    assert base64.b64decode(parse(entry).find('./attachment').text) == b'\x89PNG'


def test_pretty_output_is_equivalent():
    '''Pretty printing only changes whitespace'''
    entry = ECLEntry(category='Shift', text='hi', tags=('x',))
    pretty = entry.show(pretty=True)
    assert '\n' in pretty
    assert ET.fromstring(pretty).find('./tag').attrib['name'] == 'x'
