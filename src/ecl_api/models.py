'''
Parsed ECL entries.

xml_search returns an <entry_list> of <entry> elements, each with the
rendered entry in a <text-html> child. xml_get returns a single <entry>
with the form fields and attachments, but no entry ID.
'''
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser
from typing import Dict, List, Optional

# Timestamp formats tried when parsing; the raw string is always kept
_TIME_FORMATS = ('%m/%d/%Y %H:%M:%S', '%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S')

# Tags after which a line break is added when converting HTML to text
_BREAK_TAGS = {'br', 'p', 'div', 'tr', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
               'pre', 'table', 'ul', 'ol'}


class _TextExtractor(HTMLParser):
    '''Collects the text of an HTML document, keeping line breaks'''

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self._skip += 1
        elif tag in _BREAK_TAGS:
            self.parts.append('\n')
        elif tag in ('td', 'th'):
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self._skip = max(0, self._skip - 1)
        elif tag in _BREAK_TAGS:
            self.parts.append('\n')

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(text):
    '''
    Converts HTML to plain text, keeping line breaks and dropping
    empty lines and repeated spaces.
    '''
    if not text:
        return ''
    parser = _TextExtractor()
    parser.feed(text)
    parser.close()
    lines = (' '.join(line.split()) for line in ''.join(parser.parts).splitlines())
    return '\n'.join(line for line in lines if line)


def parse_timestamp(value):
    '''Returns a datetime, or None if the format is not recognized'''
    for fmt in _TIME_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except (TypeError, ValueError):
            continue
    return None


def _int(value):
    '''int(value), or None if missing or not a number'''
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@dataclass
class Attachment:
    '''A file or image attached to an entry'''
    type: str
    filename: str
    caption: str = ''
    url: str = ''

    @classmethod
    def from_xml(cls, elem):
        '''Builds an Attachment from an <attachment> element'''
        return cls(type=elem.get('type', ''), filename=elem.get('filename', ''),
                   caption=elem.get('caption', ''), url=elem.get('full_url', ''))


@dataclass
class Entry:  # pylint: disable=too-many-instance-attributes
    '''An ECL entry'''
    id: Optional[int]
    author: str
    category: str
    timestamp: str
    form: str = ''
    text: str = ''
    fields: Dict[str, str] = field(default_factory=dict)
    tags: List[str] = field(default_factory=list)
    attachments: List[Attachment] = field(default_factory=list)
    n_files: Optional[int] = None
    n_images: Optional[int] = None

    @property
    def time(self):
        '''The timestamp as a datetime, or None if its format is not recognized'''
        return parse_timestamp(self.timestamp)

    @classmethod
    def from_xml(cls, elem, entry_id=None):
        '''
        Builds an Entry from an <entry> element of xml_search or xml_get.

        Args:
            elem (Element): the <entry> element
            entry_id (int): the ID, for xml_get responses that do not include it
        '''
        form = elem.find('./form')
        fields = {}
        if form is not None:
            fields = {f.get('name', ''): (f.text or '') for f in form.findall('./field')}

        html_elem = elem.find('./text-html')
        if html_elem is not None:
            text = html_to_text(html_elem.text)
        else:
            text = html_to_text(fields.get('text', ''))

        eid = _int(elem.get('id'))
        return cls(
            id=eid if eid is not None else _int(entry_id),
            author=elem.get('author', ''),
            category=elem.get('category', ''),
            timestamp=elem.get('timestamp', ''),
            form=elem.get('form') or (form.get('name', '') if form is not None else ''),
            text=text,
            fields=fields,
            tags=[t.get('name', '') for t in elem.findall('./tag')],
            attachments=[Attachment.from_xml(a) for a in elem.findall('./attachment')],
            n_files=_int(elem.get('files')),
            n_images=_int(elem.get('images')),
        )

    def field_text(self):
        '''
        The form fields as plain text, one "name: value" per line, with
        HTML removed. The 'text' field is left out as it is in self.text.
        '''
        return '\n'.join(f'{name}: {html_to_text(value)}'
                         for name, value in self.fields.items()
                         if name != 'text' and value.strip())


def parse_search(text):
    '''
    Parses an xml_search response.

    Returns:
        list of Entry
    '''
    root = ET.fromstring(text)
    return [Entry.from_xml(e) for e in root.findall('./entry')]


def parse_entry(text, entry_id=None):
    '''
    Parses an xml_get response.

    Args:
        text (str): the XML response
        entry_id (int): the requested ID, stored in the entry

    Returns:
        Entry
    '''
    root = ET.fromstring(text)
    if root.tag != 'entry':
        root = root.find('./entry')
        if root is None:
            raise ValueError('No entry in the response')
    return Entry.from_xml(root, entry_id=entry_id)


__all__ = ['Attachment', 'Entry', 'html_to_text', 'parse_entry', 'parse_search',
           'parse_timestamp']
