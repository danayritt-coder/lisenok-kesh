"""Date/lesson choices from the current published schedule of the user's group."""
import hashlib
import json
from datetime import date
from .access import can_view,membership
from .domain import ValidationError
from .formatting import date_label,lesson_bundles
from .service import current

PAGE_SIZE=6


def visible(c,uid,day=None,end=None):
    if not can_view(c,uid):return []
    query = 'SELECT data FROM listed_lessons WHERE version_id=? AND group_name=?'
    args = [current(c), membership(c,uid)['group_name']]
    if day is not None:
        query += ' AND date BETWEEN ? AND ?'
        args.extend((day, end or day))
    return sorted((json.loads(row[0]) for row in c.execute(query, args)),
                  key=lambda r:(r['date'],r['start'],r['number'],r.get('subgroup',''),r['lesson_id']))


def next_day(c, uid, after):
    if not can_view(c, uid):
        return None
    return c.execute(
        'SELECT MIN(date) FROM listed_lessons WHERE version_id=? AND group_name=? AND date>?',
        (current(c), membership(c, uid)['group_name'], after),
    ).fetchone()[0]


def days(c,uid):
    if not can_view(c,uid):
        return []
    rows = c.execute(
        'SELECT DISTINCT date FROM listed_lessons WHERE version_id=? AND group_name=? ORDER BY date',
        (current(c), membership(c, uid)['group_name']),
    )
    weekdays=('Пн','Вт','Ср','Чт','Пт','Сб','Вс')
    return [(day,weekdays[date.fromisoformat(day).weekday()]+' · '+day[8:10]+'.'+day[5:7]+'.'+day[:4])
            for (day,) in rows]


def choices(c,uid,day):
    result=[]
    for parts in lesson_bundles(visible(c,uid,day)):
        first=parts[0]
        key=hashlib.sha256((first['lesson_id'] if len(parts)==1 else json.dumps(sorted(r['lesson_id'] for r in parts))).encode()).hexdigest()
        result.append({'key':key,'rows':parts,'group':first['group'],'date':day,'start':first['start'],
                       'end':parts[-1]['end'],'room':first['room'],'subject':first['subject'],
                       'number':first.get('pair_number') or str(first['number']),
                       'part':first.get('part_number','') if len(parts)==1 else ''})
    return result


def button_label(item,index):
    def shorten(value, limit):
        return value if len(value)<=limit else value[:limit-1]+'…'
    prefix = f'{index}. '
    room = shorten(item['room'] or 'не указан', 12)
    suffix = f' · каб. {room}'
    return prefix + shorten(item['subject'], 40-len(prefix+suffix)) + suffix


def card(item,index=None):
    r=item['rows'][0]
    heading=f"Пара №{item['number']}"+(' · часть '+item['part'] if item['part'] else '')
    if index is not None:heading=str(index)+'. '+heading
    lines=[heading,f"🕒 {item['start']}–{item['end']}",
           '📚 '+item['subject'],'👤 '+(r['teacher'] or 'Преподаватель не указан'),
           '🚪 Кабинет: '+(item['room'] or 'не указан в источнике')]
    if r.get('subgroup'):lines.append('Подгруппа: '+r['subgroup'])
    if r.get('address'):lines.append('Адрес: '+r['address'])
    if len(item['rows'])>1 and item['rows'][0]['end']!=item['rows'][1]['start']:
        lines.append('Части: '+', '.join(p['start']+'–'+p['end'] for p in item['rows']))
    return '\n'.join(lines)


def find(c,uid,day,key):
    if not can_view(c,uid):raise ValidationError('Для выбора своей пары подтвердите доступ к группе.')
    try:day=date.fromisoformat(day).isoformat()
    except (ValueError,TypeError):raise ValidationError('Дата выбранной пары не сохранена. Выберите день заново.') from None
    item=next((r for r in choices(c,uid,day) if r['key']==key),None)
    if item is None:raise ValidationError('Выбранная пара изменилась или удалена из расписания. Выберите её заново.')
    if not item['room']:raise ValidationError('В расписании для этой пары не указан кабинет. Маршрут построить нельзя. Выберите другую пару или уточните кабинет у сотрудника.')
    return item


def day_text(c,uid,day,page=0):
    if not can_view(c,uid):return 'Для просмотра пар подтвердите доступ к группе.'
    values=choices(c,uid,day)
    heading='📅 '+date_label(day)
    if not values:
        following = next_day(c,uid,day)
        hint = 'Следующие занятия — '+date_label(following)+'.\n' if following else ''
        return heading+'\n\nНа этот день у вашей группы нет загруженных занятий.\n'+hint+'Нажмите «Другой день».'
    page=min(max(0,page),max(0,(len(values)-1)//PAGE_SIZE));offset=page*PAGE_SIZE
    return heading+'\n👥 Группа: '+values[0]['group']+'\n\n'+\
        '\n\n──────────\n\n'.join(card(r,offset+i+1) for i,r in enumerate(values[offset:offset+PAGE_SIZE]))+\
        '\n\nВыберите пару. Покажу путь до кабинета от вашей точки. Если её ещё нет, попрошу отсканировать QR.'
