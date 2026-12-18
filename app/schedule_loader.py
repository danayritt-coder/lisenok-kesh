"""One import path shared by the admin upload and a configured folder source."""
from .importers import parse_file
from .service import preview,publish


def load_schedule(db,filename,data,options=None,auto_publish=False,actor='admin'):
    payload=parse_file(filename,data,options)
    result=preview(db,payload,filename,actor)
    if auto_publish and not result['requires_review']:
        result['publication']=publish(db,result['id'],actor=actor)
    return result
