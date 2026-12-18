"""The supplied college layout: group blocks, weekday triples, merged text cells.

No dates or end times are guessed. Slot IDs identify a group's numbered lesson
on a selected date, not the subject: a move is a cancellation plus an addition.
"""
import hashlib
import re
from datetime import date,datetime,timedelta
from .domain import ValidationError,clean,clock,dumps,iso_date

DAY_NAMES=('понедельник','вторник','среда','четверг','пятница','суббота','воскресенье')
ADAPTER='college_week_v1'
MAX_LESSONS=10000


def settings(options,source=None):
    source=source or {}
    for key in ('week_start','lesson_minutes','bell_times','numbering'):
        if key in source and key in options and source[key]!=options[key]:
            raise ValidationError('Параметр '+key+' в файле и форме не совпадает')
    week=options.get('week_start',source.get('week_start'))
    if not week:
        raise ValidationError('В файле нет дат. Выберите понедельник нужной недели в поле «Неделя расписания».')
    monday=date.fromisoformat(iso_date(week))
    if monday.weekday()!=0:
        raise ValidationError('Начало недели должно быть понедельником')
    minutes=options.get('lesson_minutes',source.get('lesson_minutes'))
    bells=options.get('bell_times',source.get('bell_times'))
    numbering=options.get('numbering',source.get('numbering','halves'))
    if numbering not in ('halves','pairs'):
        raise ValidationError('Выберите нумерацию: половины пары или отдельные пары')
    if bells is not None:
        if minutes is not None:
            raise ValidationError('Выберите один способ: расписание звонков или подтверждённая длительность')
        if not isinstance(bells,dict) or not 1<=len(bells)<=40:
            raise ValidationError('Расписание звонков должно содержать начала и окончания занятий')
        parsed={}
        for start,end in bells.items():
            a,b=clock(start),clock(end)
            if a>=b or a in parsed:
                raise ValidationError('В расписании звонков неверное время или повторное начало')
            parsed[a]=b
        return monday,{'bell_times':parsed,'lesson_minutes':None,'numbering':numbering}
    if type(minutes) is not int or not 1<=minutes<=180:
        raise ValidationError('Укажите расписание звонков или подтверждённую длительность: в файле нет времени окончания.')
    return monday,{'bell_times':None,'lesson_minutes':minutes,'numbering':numbering}


def group_name(value):
    if not isinstance(value,str):
        raise ValidationError('Название группы должно быть текстом')
    name=clean(value).translate(str.maketrans({'‑':'-','–':'-','—':'-','−':'-'}))
    if not name or len(name)>100:
        raise ValidationError('Не найдено корректное название группы')
    return name


def slot_id(group,day,number,subgroup=''):
    return 'college-slot:'+hashlib.sha256(dumps([ADAPTER,group,day,number,subgroup]).encode()).hexdigest()[:32]


def lesson(group,day,number,start,details,monday,minutes,where):
    try:
        if isinstance(number,bool) or not re.fullmatch(r'\d{1,2}',str(number)) or not 1<=int(number)<=20:
            raise ValidationError('нет корректного номера занятия (1–20)')
        start=clock(start)
        at=datetime.combine(monday+timedelta(days=day),datetime.strptime(start,'%H:%M').time())
        if minutes['bell_times'] is not None:
            if start not in minutes['bell_times']:
                raise ValidationError('в расписании звонков нет окончания для начала '+start)
            end=at.replace(hour=int(minutes['bell_times'][start][:2]),minute=int(minutes['bell_times'][start][3:]))
        else:
            end=at+timedelta(minutes=minutes['lesson_minutes'])
        if end.date()!=at.date():
            raise ValidationError('занятие заканчивается на следующие сутки')
        subject=clean(details.get('subject'))
        if not subject or re.fullmatch(r'\d+|\d{1,2}:\d{2}',subject):
            raise ValidationError('не найдено название предмета')
        raw_room=clean(details.get('room'))
        room,_,description=raw_room.partition(',')
        return {'lesson_id':slot_id(group,at.date().isoformat(),int(number)),
                'group':group,'date':at.date().isoformat(),'number':int(number),'start':start,'end':end.strftime('%H:%M'),
                'subject':subject,'teacher':clean(details.get('teacher')),'room':room.strip(),
                'room_description':description.strip(),'address':clean(details.get('address')),
                'note':clean(details.get('note')),'subgroup':'','format':'',
                'pair_number':str((int(number)+1)//2) if minutes['numbering']=='halves' else '',
                'part_number':str((int(number)-1)%2+1) if minutes['numbering']=='halves' else ''}
    except (ValueError,TypeError) as e:
        raise ValidationError(where+': '+str(e)) from e


def result(rows,groups,monday,minutes,warnings=None,skipped=0):
    if len(rows)>MAX_LESSONS:
        raise ValidationError('Слишком много занятий: не более 10000')
    if not rows:
        raise ValidationError('В файле нет занятий. Пустой файл не заменяет опубликованное расписание.')
    by_slot={};duplicates=0
    for row in rows:
        key=row['lesson_id']
        if key in by_slot:
            if row!=by_slot[key]:
                raise ValidationError(f"Разные занятия в одном месте: {row['group']}, {row['date']}, №{row['number']}. Уточните исходный файл.")
            duplicates+=1
        by_slot[key]=row
    rows=list(by_slot.values())
    previous={}
    for row in sorted(rows,key=lambda r:(r['group'],r['date'],r['start'])):
        key=(row['group'],row['date'])
        active=[r for r in previous.get(key,[]) if r['end']>row['start']]
        for prior in active:
            parallel=prior['number']==row['number'] and prior['start']==row['start'] and prior['end']==row['end'] and prior['subgroup'] and row['subgroup'] and prior['subgroup']!=row['subgroup']
            if not parallel:
                raise ValidationError(f"Занятия пересекаются: {row['group']}, {row['date']}, №{row['number']}. Проверьте длительность занятия.")
        previous[key]=active+[row]
    warnings=list(warnings or [])
    if duplicates:warnings.append(f'Совпадающих повторных строк удалено: {duplicates}.')
    if skipped:warnings.append(f'Пустых/служебных строк JSON пропущено: {skipped}.')
    missing=sum(not r['teacher'] or not r['room'] for r in rows)
    if missing:warnings.append(f'Занятий без преподавателя или кабинета в источнике: {missing}. Поля оставлены незаполненными.')
    counts={g:0 for g in groups}
    for row in rows:counts[row['group']]+=1
    return {'mode':'full','scope':{'groups':sorted(groups),'from':monday.isoformat(),'to':(monday+timedelta(days=6)).isoformat(),
              'dates':[(monday+timedelta(days=d)).isoformat() for d in range(6)]},
            'lessons':rows,'import_info':{'adapter':ADAPTER,'week_start':monday.isoformat(),**minutes,
              'groups':[{'name':g,'lessons':counts[g]} for g in sorted(groups)],'lessons':len(rows),'warnings':warnings,
              'identity':'Группа + дата + номер занятия. Перенос номера/даты — отмена и добавление.'}}


def weekly_json(obj,options):
    if set(obj)-{'group','days','week_start','lesson_minutes','bell_times','numbering'} or not isinstance(obj.get('days'),dict):
        raise ValidationError('Ожидается JSON с названием group и объектом days')
    monday,minutes=settings(options,obj)
    group=group_name(obj['group']);rows=[];skipped=0;errors=[];seen_days=set()
    for name,entries in obj['days'].items():
        day=clean(name).casefold()
        if day not in DAY_NAMES or day in seen_days or not isinstance(entries,list):
            raise ValidationError('Неверный или повторный день в days: '+str(name))
        seen_days.add(day)
        if len(entries)>1000:raise ValidationError('Слишком много строк в дне JSON')
        for i,item in enumerate(entries,1):
            where=f'JSON, {name}, строка {i}'
            if not isinstance(item,dict) or set(item)-{'number','time','subject','teacher','address','room','note'}:
                raise ValidationError(where+': неверные поля занятия')
            if any(isinstance(v,(dict,list,bool)) for v in item.values()):
                raise ValidationError(where+': поля занятия должны быть текстом, числами или null')
            # Recognise only the empty cells and numeric/time header artefacts.
            numeric=re.fullmatch(r'\d+|\d{1,2}:\d{2}',clean(item.get('subject')))
            if not any(item.values()) or item.get('number') is None and numeric and not any(item.get(k) for k in ('teacher','address','room','note')):
                skipped+=1;continue
            try:rows.append(lesson(group,DAY_NAMES.index(day),item.get('number'),item.get('time'),item,monday,minutes,where))
            except ValidationError as e:errors.append(str(e))
    if errors:
        raise ValidationError('JSON содержит повреждённые записи, ничего не загружено. '+ '; '.join(errors[:4])+f'. Ошибок: {len(errors)}. Используйте исходный Excel или исправьте JSON.')
    if not seen_days:raise ValidationError('В JSON нет дней расписания')
    # Missing weekdays are outside this JSON's authority; never cancel them.
    payload=result(rows,{group},monday,minutes,skipped=skipped)
    payload['scope']['dates']=[(monday+timedelta(days=DAY_NAMES.index(d))).isoformat() for d in sorted(seen_days)]
    return payload


def has_weekly_layout(ws):
    return any(isinstance(c.value,str) and c.value.strip().casefold() in DAY_NAMES
               for row in ws.iter_rows(max_row=min(ws.max_row,100)) for c in row)


def weekly_xlsx(wb,options):
    monday,minutes=settings(options)
    rows=[];groups=set();warnings=[];parallel_count=0
    for ws in wb:
        if not has_weekly_layout(ws):
            if any(clean(c.value) for row in ws for c in row):
                raise ValidationError('Лист «'+ws.title+'» не соответствует формату групп и дней недели')
            continue
        headers={}
        for row in ws:
            for c in row:
                if c.data_type=='f':raise ValidationError(f'{ws.title}!{c.coordinate}: формула вместо значения. Сохраните экспорт значениями.')
                if isinstance(c.value,str) and c.value.strip().casefold() in DAY_NAMES:
                    headers.setdefault(c.row,[]).append(c)
        # Resolve only single-column vertical merges, without copying headings
        # or accidentally carrying an unmerged cell into the next lesson.
        merged={}
        for m in ws.merged_cells.ranges:
            if m.min_col==m.max_col:
                for r in range(m.min_row,m.max_row+1):
                    merged[(r,m.min_col)]=(m.min_row,m.min_col)
        def value(r,col):
            cell=ws.cell(*merged.get((r,col),(r,col)))
            return cell.value
        ordered=sorted(headers)
        for idx,header in enumerate(ordered):
            if header<2:raise ValidationError('Над днями недели отсутствует строка с названиями групп')
            titles=[c for c in ws[header-1] if clean(c.value)]
            if not titles:raise ValidationError('Над днями недели нет названий групп')
            end=ordered[idx+1]-2 if idx+1<len(ordered) else ws.max_row
            for i,title in enumerate(titles):
                group=group_name(title.value)
                if group in groups:raise ValidationError('Группа повторяется в нескольких блоках: '+group)
                groups.add(group)
                right=titles[i+1].column if i+1<len(titles) else ws.max_column+1
                days=[c for c in headers[header] if title.column<=c.column<right]
                names=[c.value.strip().casefold() for c in days]
                if len(names)!=len(set(names)) or set(names)!=set(DAY_NAMES[:6]):
                    raise ValidationError(group+': ожидаются шесть отдельных блоков с понедельника по субботу')
                if days[0].column!=title.column:
                    raise ValidationError(group+': заголовок группы не совпадает с началом блока')
                for day in days:
                    if day.column+2>=right:
                        raise ValidationError(group+': неполный блок номера, времени и занятия')
                    represented=set();pairs=set();slots={}
                    for r in range(header+1,end+1):
                        raw=value(r,day.column)
                        detail=value(r,day.column+2)
                        if not clean(detail):continue
                        if raw is None:
                            raise ValidationError(f'{ws.title}!{ws.cell(r,day.column).coordinate}: у занятия нет номера')
                        number_anchor=merged.get((r,day.column),(r,day.column))
                        detail_anchor=merged.get((r,day.column+2),(r,day.column+2))
                        if (number_anchor,detail_anchor) in pairs:continue
                        pairs.add((number_anchor,detail_anchor))
                        text=str(detail).replace('\r\n','\n').replace('\r','\n').strip('\n')
                        parts=text.split('\n')
                        where=f'{ws.title}!{ws.cell(r,day.column+2).coordinate}, {group}, {day.value}'
                        if len(parts) not in (4,5):
                            raise ValidationError(where+': ожидаются строки «предмет / преподаватель / адрес / кабинет / примечание»')
                        info=dict(zip(('subject','teacher','address','room','note'),parts))
                        item=lesson(group,DAY_NAMES.index(day.value.strip().casefold()),raw,value(r,day.column+1),info,monday,minutes,where)
                        slots.setdefault(item['number'],[]).append(item)
                        represented.add(detail_anchor)
                    for r in range(header+1,end+1):
                        if clean(ws.cell(r,day.column+2).value) and (r,day.column+2) not in represented:
                            raise ValidationError(f'{ws.title}!{ws.cell(r,day.column+2).coordinate}: занятие есть, но номер или время не найдены')
                    for variants in slots.values():
                        unique=list({dumps(item):item for item in variants}.values())
                        if len(unique)>1:
                            parallel_count+=1
                            for n,item in enumerate(unique,1):
                                item['subgroup']='Параллельная запись '+str(n)
                                item['lesson_id']=slot_id(item['group'],item['date'],item['number'],item['subgroup'])
                        rows.extend(unique)
    if not groups:raise ValidationError('В Excel не найдены группы над днями недели')
    if parallel_count:warnings.append(f'Одновременных вариантов занятий: {parallel_count}. Сохранены все записи; номера подгрупп в источнике не подписаны.')
    return result(rows,groups,monday,minutes,warnings)
