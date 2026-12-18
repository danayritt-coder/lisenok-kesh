import io
import json
import zipfile
from pathlib import Path
from openpyxl import load_workbook
from .domain import ValidationError, normalize, validate_snapshot, iso_date

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10000
ADAPTERS = {}


def register(suffix, parser):
    ADAPTERS[suffix] = parser


def parse_json(data, options):
    try:
        obj = json.loads(data.decode('utf-8-sig'))
    except (ValueError, UnicodeError) as e:
        raise ValidationError('Повреждённый JSON') from e
    if not isinstance(obj, dict):
        raise ValidationError('Корень JSON должен быть объектом')
    if 'group' in obj and 'days' in obj:
        from .college_import import weekly_json
        return weekly_json(obj,options)
    return obj


def parse_xlsx(data, options):
    wb=None
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > 30 * 1024 * 1024 or len(z.infolist()) > 1000:
                raise ValidationError('Превышен размер распакованного XLSX')
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
        if any(ws.max_row>MAX_ROWS+1 or ws.max_column>1024 or ws.max_row*ws.max_column>1000000 for ws in wb):
            wb.close()
            raise ValidationError('Слишком большая таблица')
        adapter=options.get('adapter','auto')
        if adapter not in ('auto','college_week','canonical'):
            raise ValidationError('Неизвестный формат таблицы')
        from .college_import import has_weekly_layout,weekly_xlsx
        weekly=adapter=='college_week' or adapter=='auto' and 'lessons' not in wb.sheetnames and any(has_weekly_layout(s) for s in wb)
        if weekly:
            wb.close()
            wb=load_workbook(io.BytesIO(data),read_only=False,data_only=False)
            try:
                return weekly_xlsx(wb,options)
            finally:
                wb.close()
        sheet = options.get('sheet', 'lessons')
        if sheet not in wb.sheetnames:
            raise ValidationError('Нет листа ' + sheet)
        ws = wb[sheet]
        if ws.max_row > MAX_ROWS + 1 or ws.max_column > 30:
            raise ValidationError('Слишком большая таблица')
        rows = ws.iter_rows()
        headers = [str(c.value or '').strip() for c in next(rows)]
        columns = options.get('columns', {})  # canonical -> college header
        inverse = {v: k for k, v in columns.items()}
        headers = [inverse.get(h, h) for h in headers]
        if len(headers) != len(set(headers)):
            raise ValidationError('Повторяющиеся заголовки')
        lessons = []
        for row in rows:
            if all(c.value is None for c in row):
                continue
            if any(c.data_type == 'f' for c in row):
                raise ValidationError('Формулы запрещены: экспортируйте значения')
            lessons.append({h: c.value for h, c in zip(headers, row) if h})
        wb.close()
        return {**{k:v for k,v in options.items() if k not in ('adapter','week_start','lesson_minutes','bell_times','numbering')}, 'lessons': lessons}
    except ValidationError:
        raise
    except Exception as e:
        raise ValidationError('Не удалось прочитать XLSX') from e
    finally:
        if wb is not None:
            wb.close()


register('.json', parse_json)
register('.xlsx', parse_xlsx)


def parse_file(filename, data, options=None):
    if not data or len(data) > MAX_BYTES:
        raise ValidationError('Допустимый размер файла 1 байт..5 МБ')
    suffix = Path(filename).suffix.lower()
    if suffix not in ADAPTERS:
        raise ValidationError('Поддерживаются JSON и XLSX; .xls нужно конвертировать')
    if options is not None and not isinstance(options,dict):
        raise ValidationError('Параметры загрузки должны быть объектом')
    obj = ADAPTERS[suffix](data, options or {})
    if set(obj) - {'mode', 'scope', 'lessons', 'deleted_ids', 'allow_empty', 'sheet', 'columns', 'test_data','import_info'}:
        raise ValidationError('Неизвестные поля импорта')
    if obj.get('mode') not in ('full', 'partial'):
        raise ValidationError('Укажите mode: full или partial')
    if not isinstance(obj.get('lessons'), list) or len(obj['lessons']) > MAX_ROWS:
        raise ValidationError('lessons должен быть массивом до 10000 строк')
    obj['lessons'] = [normalize(row) for row in obj['lessons']]
    validate_snapshot(obj['lessons'])
    deleted = obj.get('deleted_ids', [])
    if not isinstance(deleted, list) or any(not isinstance(k, str) or not k or len(k) > 128 for k in deleted) or len(deleted) != len(set(deleted)):
        raise ValidationError('Неверный deleted_ids')
    if obj['mode'] == 'full':
        scope = obj.get('scope')
        if not isinstance(scope, dict) or not {'groups','from','to'}<=set(scope) or set(scope)-{'groups','from','to','dates'}:
            raise ValidationError('Полный импорт требует scope: groups/from/to')
        if not isinstance(scope['groups'], list) or not scope['groups'] or any(not isinstance(g, str) or not g.strip() for g in scope['groups']):
            raise ValidationError('scope.groups должен быть непустым списком')
        scope['from'], scope['to'] = iso_date(scope['from']), iso_date(scope['to'])
        if 'dates' in scope:
            if not isinstance(scope['dates'],list) or not 1<=len(scope['dates'])<=366:
                raise ValidationError('scope.dates должен быть непустым списком дат')
            scope['dates']=sorted(set(iso_date(d) for d in scope['dates']))
            if any(not scope['from']<=d<=scope['to'] for d in scope['dates']):
                raise ValidationError('Дата scope.dates вне периода')
        if scope['from'] > scope['to'] or deleted:
            raise ValidationError('Неверный scope или deleted_ids в full')
        if not obj['lessons'] and obj.get('allow_empty') is not True:
            raise ValidationError('Пустой полный импорт требует allow_empty=true')
    return obj
