"""Readable plain-text VK messages; VK messages do not render Markdown."""
from datetime import date
from itertools import groupby
from datetime import datetime
from zoneinfo import ZoneInfo


def format_event(row,timezone='Europe/Moscow'):
    at=datetime.fromisoformat(row['starts_at']).astimezone(ZoneInfo(timezone))
    return row['title']+'\n📅 '+date_label(at.date().isoformat())+'\n🕒 '+at.strftime('%H:%M')+'\n\n'+row['body']

MONTHS=('января','февраля','марта','апреля','мая','июня','июля','августа','сентября','октября','ноября','декабря')
WEEKDAYS=('понедельник','вторник','среда','четверг','пятница','суббота','воскресенье')


def date_label(value):
    d=date.fromisoformat(value)
    return f'{d.day} {MONTHS[d.month-1]} {d.year}, {WEEKDAYS[d.weekday()]}'


def lesson_bundles(rows):
    """Combine only confirmed adjacent halves with the same published details."""
    groups = {}
    for index, row in enumerate(rows):
        if row.get('pair_number') and row.get('part_number') in ('1', '2'):
            fields = ('date', 'group', 'pair_number', 'subject', 'teacher', 'room', 'subgroup',
                      'format', 'address', 'room_description', 'note')
            key = tuple(row.get(field, '') for field in fields)
            groups.setdefault(key, []).append((index, row))
    bundles = []
    paired = set()
    for candidates in groups.values():
        if len(candidates) != 2:
            continue
        (i, first), (j, second) = sorted(candidates, key=lambda item: item[1]['start'])
        if (first['part_number'] == '1' and second['part_number'] == '2'
                and second['number'] == first['number'] + 1 and first['end'] <= second['start']):
            bundles.append([first, second])
            paired.update((i, j))
    bundles.extend([row] for i, row in enumerate(rows) if i not in paired)
    return sorted(bundles, key=lambda parts: (parts[0]['start'], parts[0]['number'],
                                              parts[0].get('subgroup', ''), parts[0].get('lesson_id', '')))


def gap_text(start, end, label):
    def minutes(clock):
        hour, minute = map(int, clock.split(':'))
        return hour * 60 + minute
    return f'☕ {label}: {start}–{end} ({minutes(end) - minutes(start)} мин.)'


def lesson_block(row, second=None):
    heading=f"Пара №{row.get('pair_number') or row['number']}"
    if row.get('part_number') and second is None:
        heading += f" · часть {row['part_number']}"
    time=f"{row['start']}–{row['end']}"
    if second and row['end']==second['start']:
        time=f"{row['start']}–{second['end']}"
    elif second:
        time += f", {second['start']}–{second['end']}"
    lines=[heading, '🕒 Время: '+time,
           f"📚 Предмет: {row['subject']}",
           f"👤 Преподаватель: {row['teacher'] or 'не указан в источнике'}",
           f"🚪 Кабинет: {row['room'] or 'не указан в источнике'}"]
    description=(row.get('room_description') or '').strip()
    if description and description.casefold() not in ('аудитория','кабинет',str(row.get('room') or '').casefold()):
        lines.append('Аудитория: '+description)
    if row.get('address'):
        lines.append('📍 Адрес: '+row['address'])
    if row.get('subgroup'):
        lines.append('Подгруппа: '+row['subgroup'])
    if row.get('format'):
        lines.append('Формат: '+row['format'])
    if row.get('note'):
        lines.append('Примечание: '+row['note'])
    if second and row['end'] < second['start']:
        lines.append(gap_text(row['end'], second['start'], 'Перерыв'))
    return '\n'.join(lines)


def format_schedule(lessons, title='🦊 Расписание'):
    rows=sorted(lessons,key=lambda r:(r['date'],r['group'],r['start'],r['number'],r.get('subgroup','')))
    if not rows:
        return 'На выбранный период загруженных занятий нет.'
    blocks=[]
    for (day,group),items in groupby(rows,key=lambda r:(r['date'],r['group'])):
        heading=f'📅 {date_label(day)}\n👥 Группа: {group}'
        previous_end=None;previous_number=None
        for i,parts in enumerate(lesson_bundles(list(items))):
            row = parts[0]
            if previous_end and row['start']>previous_end:
                label='Перерыв' if row['number']==previous_number+1 else 'Окно между занятиями'
                blocks.append(gap_text(previous_end, row['start'], label))
            blocks.append((heading+'\n\n' if i==0 else '')+lesson_block(*parts))
            if not previous_end or parts[-1]['end'] >= previous_end:
                previous_end, previous_number = parts[-1]['end'], parts[-1]['number']
    return title+'\n\n'+'\n\n──────────\n\n'.join(blocks)


def current_lesson_text(rows, now):
    clock = now.strftime('%H:%M')
    # A continuous pair has one end time. A break, subgroup or room change matters.
    intervals=[]
    for parts in lesson_bundles(rows):
        if len(parts)==2 and parts[0]['end']==parts[1]['start']:
            intervals.append({**parts[0], 'end':parts[1]['end'], 'part_number':''})
        else:
            intervals.extend(parts)

    def time_until(value):
        hour, minute = map(int, value.split(':'))
        hours, minutes = divmod((hour - now.hour) * 60 + minute - now.minute, 60)
        if not hours:
            return f'{minutes} мин'
        return f'{hours} ч {minutes} мин' if minutes else f'{hours} ч'

    current = [row for row in intervals if row['start'] <= clock < row['end']]
    if current:
        title = 'Сейчас по расписанию'
        ends = {row['end'] for row in current}
        if len(ends) == 1:
            title += f" · до конца занятия {time_until(current[0]['end'])}"
        return format_schedule(current, title=title)
    following = [row for row in intervals if row['start'] > clock]
    if following:
        start = min(row['start'] for row in following)
        next_rows = [row for row in following if row['start'] == start]
        title = 'Сейчас перерыв.' if len(following) < len(intervals) else 'Занятия ещё не начались.'
        return format_schedule(next_rows, title=f'{title}\nНачало в {start} · через {time_until(start)}')
    if rows:
        return 'По расписанию на сегодня пары закончились.'
    return 'На сегодня у вашей группы загруженных занятий нет.'


def message_parts(message, limit=3500):
    """Prefer paragraph boundaries over splitting a field in the middle."""
    if not message:
        return ['']
    parts=[]
    remaining=message
    while len(remaining)>limit:
        boundary=remaining.rfind('\n\n',0,limit+1)
        if boundary<limit//3:
            boundary=remaining.rfind('\n',0,limit+1)
        if boundary<limit//3:
            boundary=limit
        parts.append(remaining[:boundary])
        remaining=remaining[boundary:].lstrip('\n')
    if remaining:
        parts.append(remaining)
    return parts
