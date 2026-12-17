'''
Who is on shift, read from the most recent start-of-shift checklist entry.

The ECL has a shift schedule ("Who's on shift now"), but it is only in the
web interface, which the XML API cannot reach. SBND shifters instead post a
"Start of Shift Checklist" form at the start of each shift, whose fields
name the shifter and the Run Coordinators and copy the on-call table.

This is a snapshot taken when the shift started: it can be several hours
old and does not show later changes, and it is missing if a shifter did not
post the checklist.

The form and field names below are those of the SBND checklist; pass a
different ChecklistLayout for another logbook.
'''
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional

from .models import Entry, html_to_text


@dataclass(frozen=True)
class ChecklistLayout:  # pylint: disable=too-many-instance-attributes
    '''Where the shift information is in the checklist form'''
    category: str = 'Shift'
    # Matched as a prefix, case ignored, so that new versions ("- v5") still match
    form_prefix: str = 'Start of Shift Checklist'
    shifter: str = 'Shifter name'
    shift_type: str = 'Type of shift'
    on_site: str = 'Shifter location'
    remote_location: str = 'Shifter remote location'
    shadow: str = 'Shadow shifter name'
    run_coordinator: str = 'Run Coordinator'
    on_call: str = 'On-call experts'


SBND_LAYOUT = ChecklistLayout()


@dataclass
class OnCall:  # pylint: disable=too-many-instance-attributes
    '''
    One row of the on-call table. It lists experts and also control-room
    shifters: role is e.g. "Expert 1" or "Weekday Swing", and area is the
    system (e.g. "Slow Controls") or "Control Room".
    '''
    name: str
    institution: str = ''
    phone: str = ''
    role: str = ''
    area: str = ''
    start: str = ''
    end: str = ''
    complete: bool = True


@dataclass
class ShiftInfo:  # pylint: disable=too-many-instance-attributes
    '''The shift information of one checklist entry'''
    entry: Entry
    shifter: str = ''
    shift_type: str = ''
    on_site: str = ''
    remote_location: str = ''
    shadow: str = ''
    run_coordinators: List[str] = field(default_factory=list)
    on_call: List[OnCall] = field(default_factory=list)


def is_checklist(entry: Entry, layout: ChecklistLayout = SBND_LAYOUT) -> bool:
    '''True if the entry was made with the start-of-shift checklist form'''
    return entry.form.strip().lower().startswith(layout.form_prefix.lower())


def parse_on_call(value: str) -> List[OnCall]:
    '''
    Parses the on-call table: one row per line, columns separated by tabs:
    first name, last name, institution, phone, role, area, start, end.
    Rows with fewer columns (e.g. cut by the form) are kept with
    complete=False.
    '''
    rows = []
    for line in re.split(r'<br\s*/?>|\n', value or '', flags=re.IGNORECASE):
        cols = [' '.join(html_to_text(c).split()) for c in line.split('\t')]
        while cols and not cols[-1]:
            cols.pop()
        if not any(cols):
            continue
        if len(cols) < 2:
            # Not tab-separated: keep the text as the name
            rows.append(OnCall(name=cols[0], complete=False))
            continue
        complete = len(cols) >= 8 and all(cols[:8])
        cols += [''] * (8 - len(cols))
        rows.append(OnCall(name=f'{cols[0]} {cols[1]}'.strip(), institution=cols[2],
                           phone=cols[3], role=cols[4], area=cols[5],
                           start=cols[6], end=cols[7], complete=complete))
    return rows


def _split_names(value: str) -> List[str]:
    return [n.strip() for n in re.split(r'[,;\n]| and ', value) if n.strip()]


def parse_checklist(entry: Entry, layout: ChecklistLayout = SBND_LAYOUT) -> ShiftInfo:
    '''Extracts the shift information from a checklist entry from get_entry'''
    def text(name):
        return html_to_text(entry.fields.get(name, '')).strip()

    return ShiftInfo(
        entry=entry,
        shifter=text(layout.shifter),
        shift_type=text(layout.shift_type),
        on_site=text(layout.on_site),
        remote_location=text(layout.remote_location),
        shadow=text(layout.shadow),
        run_coordinators=_split_names(text(layout.run_coordinator)),
        on_call=parse_on_call(entry.fields.get(layout.on_call, '')),
    )


def latest_checklist(ecl, after: str = '2days',
                     layout: ChecklistLayout = SBND_LAYOUT) -> Optional[ShiftInfo]:
    '''
    Finds the newest start-of-shift checklist posted after the given time
    and returns its shift information, or None if there is none.

    Args:
        ecl (ECL): the client
        after (str): how far back to look, e.g. "2days"
        layout (ChecklistLayout): form and field names

    Raises:
        ECLError: if a request fails
    '''
    entries = ecl.search_entries(category=layout.category, after=after, limit=100)
    found = [e for e in entries if is_checklist(e, layout)]
    if not found:
        return None
    newest = max(found, key=lambda e: (e.time is not None, e.time, e.id or 0))
    full = ecl.fetch_entry(newest.id)
    if full.id is None:
        full.id = newest.id
    return parse_checklist(full, layout)


__all__ = ['ChecklistLayout', 'OnCall', 'SBND_LAYOUT', 'ShiftInfo', 'is_checklist',
           'latest_checklist', 'parse_checklist', 'parse_on_call']
