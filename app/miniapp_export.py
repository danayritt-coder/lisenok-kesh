"""Export public static scanner assets only. No bot/admin token is exported."""
import argparse
import json
from pathlib import Path
from .local import load_env
from .config import Settings


FILES=('index.html','scanner.css','scanner-core.js','scanner.js','autumn-scene.webp',
       'autumn-campus.webp','map-data.js','map-route.js','map-geo.js','map-fox.js','map-view.js','map.js','map.css')


def export_scanner(destination,group_id):
    if type(group_id) is not int or group_id<=0:raise ValueError('Настройте настоящий VK_GROUP_ID')
    destination=Path(destination);destination.mkdir(parents=True,exist_ok=True)
    for name in FILES:
        (destination/name).write_bytes((Path(__file__).parent/'miniapp_static'/name).read_bytes())
    (destination/'config.js').write_text('window.LISENOK_CONFIG='+json.dumps({'groupId':group_id},separators=(',',':'))+';\n',encoding='utf-8')
    return destination


def main():
    root=Path(__file__).resolve().parent.parent
    load_env(root/'.env')
    args=argparse.ArgumentParser();args.add_argument('--directory',required=True)
    out=export_scanner(args.parse_args().directory,Settings().vk_group_id)
    print('Экспортирована публичная страница сканера:',out)
    print('Страница не содержит административного/VK-токена и расписаний учеников.')


if __name__=='__main__':main()
