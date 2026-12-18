"""Generate a portable review page over unmodified user-supplied photos."""
import argparse
import json
import tempfile
from pathlib import Path
from .navigation_photo_plan import build

PAGE='''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Учебная схема по фотографиям · Лисёнок КЭШ</title>
<style>*{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#1c304a;font:16px/1.5 system-ui,sans-serif}header{padding:20px 28px;background:#fff;border-bottom:1px solid #dce3ee}h1{margin:0;font-size:26px}header p{margin:5px 0}.notice{background:#fff1db;border:1px solid #e3bd7c;padding:14px;border-radius:12px}main{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:20px;padding:20px;max-width:1500px;margin:auto}.panel{background:white;border:1px solid #dce3ee;border-radius:16px;padding:18px}label{display:block;margin:12px 0}select{width:100%;padding:10px;border:1px solid #c5d2e3;border-radius:8px;font:inherit}button{padding:10px 15px;border:1px solid #cbd8e8;border-radius:9px;background:white;color:#1c304a;font:inherit;cursor:pointer}button.active{background:#c45115;color:white}#stage{overflow:auto;max-height:78vh;border-radius:10px;background:#e8edf3}#sheet{position:relative;width:100%}#image{display:block;width:100%;height:auto}#overlay{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}#markers{position:absolute;inset:0;pointer-events:none}.pin{position:absolute;transform:translate(-50%,-50%);font-size:12px;line-height:1.3;font-weight:750;padding:3px 5px;min-width:22px;background:#fff;color:#143d67;border:2px solid #23669d;border-radius:5px;pointer-events:auto;cursor:pointer}.pin.checkpoint{border-color:#6f4216;color:#6f4216;background:#fff6dc}.pin.selected{background:#e55718;color:white;border-color:#a33505;z-index:2}#steps{padding-left:22px}#steps li{margin:9px 0}.legend{font-size:14px;color:#566c84}.error{color:#a62d25}.toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px}summary{cursor:pointer;font-weight:700}footer{max-width:1460px;margin:0 auto 24px;padding:0 20px;color:#52657c;font-size:14px}@media(max-width:900px){main{grid-template-columns:1fr}aside{grid-row:1}#stage{max-height:65vh}header{padding:16px}}</style>
<header><h1>Лисёнок КЭШ · учебная схема здания</h1><p>Фотографии планов сохранены без изменений; отметки нанесены поверх в отдельном слое.</p><p class="notice">Номера 101–116, 201–210, 301–310 и расположение столовой условные. Расположение дверей и проходы требуют проверки на месте. Это учебная навигация, не инструкция по эвакуации.</p></header>
<main><section class="panel"><div class="toolbar"><button data-floor="1">1 этаж</button><button data-floor="2">2 этаж</button><button data-floor="3">3 этаж</button><label>Масштаб <input id="zoom" type="range" min="70" max="200" value="100"></label></div><p class="legend">Синие метки — условные номера; А/Б — левая/правая лестница на фотографии. Нажмите на номер или название, чтобы выбрать цель.</p><div id="stage"><div id="sheet"><img id="image" alt="Исходная фотография плана этажа"><svg id="overlay" viewBox="0 0 1000 1000" preserveAspectRatio="none"></svg><div id="markers"></div></div></div></section>
<aside class="panel"><h2>Проверка учебного пути</h2><label>Откуда<select id="start"></select></label><label>Куда<select id="target"></select></label><label><input id="accessible" type="checkbox"> Без лестниц</label><p id="result" role="status"></p><ol id="steps"></ol><details><summary>На чём основана схема</summary><p>Главный вход снизу по центру плана 1-го этажа подтвердил пользователь. Коридоры и лестничные зоны перенесены приблизительно с фотографий. Перед лестницей В на первом этаже слева находятся кабинеты 111–116, справа — столовая. Их расположение условное. К спортзалу и актовому залу поднимитесь по лестнице В на второй этаж.</p><p>Учебные кабинеты размечают выбранные помещения, а не все комнаты здания. Метры, время пути, ширина дверей и фактическая доступность неизвестны. Связи этажей по лестницам пока являются предположением.</p><p>Между верхним и нижним блоками на 2-м/3-м этажах проход не добавлен. Над залами на 3-м этаже указан «Второй свет»: кабинетов там нет в учебном графе. Лифт на фото не обозначен.</p></details><p><a href="plan-data.json" download>Скачать учебные точки и переходы JSON</a></p></aside></main><footer>Страница работает локально и ничего не отправляет в интернет. Отметка кабинета на плане не подтверждает его реальное название. Для бота используются отдельные QR из комплекта.</footer>
<script>const PLAN=__DATA__;
const $=id=>document.getElementById(id),points=new Map(PLAN.points.map(p=>[p.id,p]));let floor='1',path=[];
for(const id of PLAN.preview_starts)$('start').add(new Option(PLAN.preview_labels[id],id));
for(const p of PLAN.points)if(p.classroom)$('target').add(new Option(p.classroom+' · '+p.floor+' этаж (учебное)',p.id));
$('start').value='photo-v1-entry';$('target').value='photo-v1-room-205';
function draw(){document.querySelectorAll('[data-floor]').forEach(b=>b.classList.toggle('active',b.dataset.floor===floor));$('image').src='floor-'+floor+'.png';$('markers').replaceChildren();$('overlay').replaceChildren();
 for(const p of PLAN.points){if(p.floor!==floor)continue;const xy=PLAN.layout[p.id];if(!p.classroom&&p.kind!=='stairs'&&p.kind!=='entrance')continue;const b=document.createElement('button');b.className='pin'+(p.classroom?'':' checkpoint')+(p.id===$('target').value?' selected':'');b.style.left=xy.x*100+'%';b.style.top=xy.y*100+'%';b.textContent=p.classroom|| (p.kind==='entrance'?'Вход':p.id.includes('stairs-a')?'А':p.id.includes('stairs-b')?'Б':'В');b.title=p.label;b.onclick=()=>{if(p.classroom){$('target').value=p.id;calculate();}else{$('start').value=p.id;calculate();}};$('markers').append(b);}
 for(let i=1;i<path.length;i++){const a=PLAN.layout[path[i-1]],b=PLAN.layout[path[i]];if(a.floor!==floor||b.floor!==floor)continue;const line=document.createElementNS('http://www.w3.org/2000/svg','line');for(const [k,v] of Object.entries({x1:a.x*1000,y1:a.y*1000,x2:b.x*1000,y2:b.y*1000,stroke:'#de5417','stroke-width':4,'vector-effect':'non-scaling-stroke'}))line.setAttribute(k,v);$('overlay').append(line);}}
function calculate(){
 const key=$('start').value+'|'+$('target').value+'|'+($('accessible').checked?'1':'0');
 const result=PLAN.route_previews[key];path=[];$('steps').replaceChildren();$('result').className='';
 if(!result){$('result').textContent='Маршрут без лестниц между этими точками не найден. Данные о лифте или пандусе отсутствуют.';$('result').className='error';draw();return;}
 path=result.path;$('result').textContent=path.length===1?'Вы уже у цели.':result.orientation;
 for(const text of result.steps){const li=document.createElement('li');li.textContent=text;$('steps').append(li);}draw();
}
document.querySelectorAll('[data-floor]').forEach(b=>b.onclick=()=>{floor=b.dataset.floor;draw();});$('zoom').oninput=()=>{$('sheet').style.width=$('zoom').value+'%';};for(const id of ['start','target'])$(id).onchange=()=>{floor=points.get($(id).value).floor;calculate();};$('accessible').onchange=calculate;calculate();</script></html>'''


def export(directory):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    from .db import Database
    from .navigation_photo_plan import seed
    from .navigation import route
    from .domain import ValidationError
    plan=build()
    from .stair_qr import doorways
    plan['preview_labels']={d['code']:f"{d['title']} · {d['floor']} этаж" for d in doorways()}
    plan['preview_starts']=list(plan['preview_labels'])
    plan['route_previews']={}
    with tempfile.TemporaryDirectory(prefix='lisenok-photo-preview-') as temporary:
        db=Database(Path(temporary)/'preview.db');db.migrate()
        with db.tx() as c:seed(c)
        with db.read() as c:
            for start in plan['preview_starts']:
                for target in (p['id'] for p in plan['points'] if p.get('classroom')):
                    for accessible in (False,True):
                        key=start+'|'+target+'|'+str(int(accessible))
                        try:
                            result=route(c,start,target,accessible)
                            plan['route_previews'][key]={k:result[k] for k in ('path','steps','orientation')}
                        except ValidationError:plan['route_previews'][key]=None
    data=json.dumps(plan,ensure_ascii=False,indent=2)
    (directory/'plan-data.json').write_text(data+'\n',encoding='utf-8')
    (directory/'index.html').write_text(PAGE.replace('__DATA__',data.replace('</','<\\/')),encoding='utf-8')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--directory',required=True)
    export(parser.parse_args().directory)
