"""Strict provider link validation for an attended, operator-controlled meeting."""
import re
from urllib.parse import urlsplit, parse_qsl


def validate_target(url):
    if not isinstance(url,str) or len(url)>2048 or any(ord(c)<32 or c=='\\' for c in url): raise ValueError('Invalid meeting URL')
    try:
        parsed=urlsplit(url)
        port=parsed.port
    except ValueError as exc: raise ValueError('Invalid meeting URL') from exc
    if parsed.scheme!='https' or parsed.username is not None or parsed.password is not None or port not in (None,443) or parsed.fragment:
        raise ValueError('Use an HTTPS meeting link without credentials or a fragment')
    host=(parsed.hostname or '').lower();path=parsed.path
    if host=='meet.google.com' and re.fullmatch(r'/[a-z]{3}-[a-z]{4}-[a-z]{3}/?',path): provider='Google Meet'
    elif host in ('teams.microsoft.com','teams.live.com') and (re.match(r'^/l/meetup-join/[^/]+/[^/]+/?$',path) or re.match(r'^/meet/\d+/?$',path)): provider='Microsoft Teams'
    elif host=='zoom.us' and re.fullmatch(r'/(?:j|wc/join)/\d{9,11}/?',path): provider='Zoom'
    else: raise ValueError('Unsupported meeting host or path')
    allowed={'Google Meet':{'authuser','hs','pli'},'Microsoft Teams':{'context','tenantId','p'},'Zoom':{'pwd'}}[provider]
    for key,value in parse_qsl(parsed.query,keep_blank_values=True):
        if key not in allowed or '://' in value or '\\' in value or any(ord(c)<32 for c in value): raise ValueError('Unsupported meeting-link parameter')
    return {'provider':provider,'url':url,'mode':'attended','admission':'operator-confirmed only','autonomous_join':'not implemented'}
