"""Print QR labels for existing teaching-plan checkpoints without changing VK or the database."""
import argparse
import html
import os
import json
import zipfile
from pathlib import Path
import qrcode
from .navigation import qr_link
from .navigation_photo_plan import build, PREFIX, NOTICE
from .photo_directions import pose, stair
from .config import Settings
from .local import load_env


# One pair per A4 sheet. The first two sheets can be printed separately when
# the six original A/B signs are already in place. Keep their filenames stable.
CHECKPOINTS = (
    ('entry', '1-entrance.png'),
    ('canteen', '1-canteen.png'),
    ('f1-hall-stairs', '1-V.png'),
    ('f2-hall-stairs', '2-V.png'),
    *((f'f{floor}-stairs-{side}', f'{floor}-{side.upper()}.png')
      for floor in (1, 2, 3) for side in ('a', 'b')),
)


def doorways():
    data = build()
    result = []
    for suffix, filename in CHECKPOINTS:
        key = PREFIX + suffix
        layout = data['layout'][key]
        floor = int(layout['floor'])
        letter = stair(key)
        if suffix == 'entry':
            title, where, side = 'Главный вход', 'Внутри здания, у входной двери', 'inside'
        elif suffix == 'canteen':
            title, where, side = 'Столовая', 'У входа в столовую со стороны коридора', 'corridor'
        else:
            title = f'Лестница {letter}'
            block = 'Блок залов' if letter == 'В' else 'Учебный блок'
            where, side = f'{block} · у двери со стороны коридора', 'corridor'
        result.append({
            'code': key, 'floor': floor, 'stair': letter, 'side': side, 'filename': filename,
            'title': title, 'label': f'{floor} этаж · {title} · {where}', 'placement': where,
            'start_pose': pose(key, data)[1], 'layout': layout, 'test_data': True,
        })
    return result


def export(directory,group_id,app_id):
    if type(group_id) is not int or group_id<=0 or type(app_id) is not int or app_id<=0:
        raise ValueError('Настройте настоящие VK_GROUP_ID и VK_MINI_APP_ID перед выпуском QR')
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    records=[];cards=[]
    for item in doorways():
        link=qr_link(group_id,item['code'],mini_app_id=app_id)
        qrcode.make(link).save(directory/item['filename'],format='PNG')
        records.append({**item,'url':link})
        heading = f"{item['floor']} этаж · {item['title']}".upper()
        cards.append('<article class="card"><p class="tag">ЛИСЁНОК КЭШ · УЧЕБНАЯ НАВИГАЦИЯ</p>'
                     '<h2>'+html.escape(heading)+'</h2>'
                     '<p class="where">'+html.escape(item['placement'])+'</p>'
                     '<img alt="QR · '+html.escape(heading)+'" src="'+item['filename']+'">'
                     '<p class="instruction">В боте «Лисёнок КЭШ» нажмите «Сканировать QR».<br>Наведите камеру на код и выберите цель на карте.</p>'
                     '<p class="instruction">'+html.escape(item['start_pose'])+'</p>'
                     '<p class="small">Уже выбрали цель? Маршрут начнётся здесь.<br>На другом этаже отсканируйте местный QR.</p>'
                     '<p class="study">Номера кабинетов и место столовой условные. Проходы требуют проверки.</p></article>')
    page='''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>QR для навигации · Лисёнок КЭШ</title>
<style>
*{box-sizing:border-box}
body{font:16px/1.4 system-ui,sans-serif;color:#172e48;background:#f1f4f9;margin:0}
header,main{max-width:760px;margin:auto;padding:20px}
header p{margin:8px 0}
.card{background:white;border:2px solid #183953;border-radius:16px;padding:22px;margin-bottom:20px;text-align:center;break-inside:avoid}
.tag{font-size:12px;letter-spacing:.09em;color:#a34512;font-weight:800;margin:0 0 8px}
h2{font-size:30px;margin:0}
.where{font-size:19px;margin:8px 0}
.card img{width:250px;max-width:100%;height:auto;display:block;margin:auto}
.instruction{font-weight:650}
.small{font-size:14px}
.study{font-weight:700;color:#934310;font-size:13px}
@media screen and (max-width:480px){
  header,main{padding:12px}
  header h1{font-size:23px}
  .card{padding:16px 12px}
  .where{font-size:16px}
  h2{font-size:22px}
}
@page{size:A4;margin:10mm}
@media print{
  body{background:white}
  header{display:none}
  main{max-width:none;margin:0;padding:0}
  .card{height:135mm;margin:0 0 6mm;border-radius:0;padding:7mm}
  .card:nth-child(2n){margin-bottom:0;break-after:page}
  .card img{width:56mm}
  .tag{font-size:11px}
  h2{font-size:26px}
  .where{font-size:16px;margin:4px 0}
  .instruction{font-size:14px;margin:5px 0}
  .small{font-size:12px;margin:4px 0}
  .study{font-size:11px;margin:4px 0}
}
</style>
<header><h1>QR для навигации по колледжу</h1><p><strong>Лист 1</strong> — главный вход и столовая. <strong>Лист 2</strong> — лестница В на первом и втором этажах. <strong>Листы 3–5</strong> — лестницы А и Б на каждом этаже.</p><p>Нажмите Ctrl+P, выберите A4, масштаб 100% и отключите колонтитулы. Разрежьте листы пополам. Сверьте название и этаж перед размещением.</p></header><main>'''+''.join(cards)+'</main></html>'
    (directory/'PRINT.html').write_text(page,encoding='utf-8')
    manifest={'schema':'lisenok.stair-doorways.v1','notice':NOTICE,'group_id':group_id,'app_id':app_id,
              'one_qr_per_door':True,'doorways':records}
    (directory/'PLACEMENT.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (directory/'READ-ME.txt').write_text(
        'ЛИСЁНОК КЭШ · QR ДЛЯ НАВИГАЦИИ\n\n'
        'Откройте PRINT.html. Если лестницы А и Б уже размечены, распечатайте только листы 1 и 2.\n'
        'В именах файлов A — лестница А слева на плане, B — лестница Б справа, V — лестница В у залов.\n\n'
        + ''.join(f"{r['filename']} — {r['label']}\n" for r in records)
        + '\nВ боте нажмите «Сканировать QR» и наведите камеру на табличку. На карте выберите цель. '
        'Если цель уже выбрана, новый QR пересчитает путь к ней.\n'
        'На каждом этаже используйте свой код. Схема photo-plan-v1 учебная. Номера кабинетов и место '
        'столовой условные. Перед размещением сверьте точки на месте.\n',encoding='utf-8')
    return manifest


def archive(directory,destination):
    directory=Path(directory)
    names=['PRINT.html','PLACEMENT.json','READ-ME.txt']+[item['filename'] for item in doorways()]
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED) as bundle:
        for name in names:bundle.write(directory/name,name)


def main():
    root=Path(__file__).resolve().parent.parent;os.chdir(root);load_env(root/'.env')
    parser=argparse.ArgumentParser();parser.add_argument('--directory',default=str(root/'stair-qr'))
    args=parser.parse_args();settings=Settings()
    application=settings.vk_mini_app_id
    if Path(settings.db_path).is_file():
        from .db import Database
        from .miniapp import app_id
        with Database(settings.db_path).read() as c:application=app_id(c,settings)
    manifest=export(args.directory,settings.vk_group_id,application)
    archive(args.directory,Path(args.directory).with_suffix('.zip'))
    print('Подготовлено табличек:',len(manifest['doorways']))
    print('Откройте:',Path(args.directory)/'PRINT.html')
    print('Настройки VK и база не изменялись. Кабинеты и переходы остаются учебными.')


if __name__=='__main__':main()
