"""Inspect or explicitly create/update a saved assistant without logging secrets.

Default is read-only validation. Uses .env from repository root, with actual
process environment taking precedence. Bearer credentials are created in the
Vapi dashboard so their token never appears in a generated config or arguments.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[2]

def load_env():
    path = ROOT / '.env'
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('export '):
                line = line[7:]
            key, sep, raw = line.partition('=')
            if sep and key.strip().replace('_', '').isalnum():
                parts = shlex.split(raw, comments=True)
                os.environ.setdefault(key.strip(), ' '.join(parts))

def request(method, path, body=None):
    req = urllib.request.Request('https://api.vapi.ai' + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Authorization': 'Bearer ' + os.environ['VAPI_PRIVATE_API_KEY'], 'Content-Type':'application/json'}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise SystemExit(f'Vapi returned HTTP {exc.code}; response body withheld to protect configuration secrets.')
    except (urllib.error.URLError, TimeoutError):
        raise SystemExit('Could not reach Vapi. No credentials were printed.')

def validate(assistant, kind='browser'):
    checkin = kind == 'checkin'
    generated = json.loads(subprocess.check_output([sys.executable, str(ROOT/'config/voice/build_checkin_assistant.py')], env=os.environ)) if checkin else None
    expected_tools = [tool for tool in generated['model']['tools'] if tool['type']=='function'] if checkin else json.loads((ROOT/'config/voice/tools.json').read_text())
    expected_names = {tool['function']['name'] for tool in expected_tools}
    model = assistant.get('model') or {}
    tools = model.get('tools') or []
    actual_functions = {tool.get('function', {}).get('name'): tool.get('function') for tool in tools}
    actual_names = {(tool.get('function') or {}).get('name') for tool in tools}
    server = assistant.get('server') or {}
    origin = os.environ.get('APP_ORIGIN', '').rstrip('/')
    credential = os.environ.get('VAPI_CREDENTIAL_ID')
    checks = {
        'expected inline function tools': expected_names.issubset(actual_names),
        'versioned function parameter schemas': all(actual_functions.get(tool['function']['name'], {}).get('parameters') == tool['function']['parameters'] for tool in expected_tools),
        'versioned assistant instructions': any(msg.get('role') == 'system' and msg.get('content') == (ROOT/('config/voice/checkin-instructions.txt' if checkin else 'config/voice/instructions.txt')).read_text() for msg in model.get('messages', [])),
        'saved HTTPS webhook URL': origin.startswith('https://') and server.get('url') == origin + '/api/voice/webhook',
        'saved server credential reference': bool(credential) and server.get('credentialId') == credential,
        'multilingual transcription': (assistant.get('transcriber') or {}).get('language') == 'multi',
        'tool calls enabled': 'tool-calls' in assistant.get('serverMessages', []),
    }
    for label, passed in checks.items():
        print(('PASS ' if passed else 'CHECK ') + label)
    if not all(checks.values()):
        raise SystemExit(1)
    print('Saved assistant configuration verified. Live Hindi speech and credential delivery still require a browser call.')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--create-assistant', action='store_true', help='Create a new saved assistant from versioned config')
    mode.add_argument('--update-assistant', action='store_true', help='Update the configured saved assistant from versioned config')
    parser.add_argument('--kind', choices=['browser','checkin'], default='browser', help='Select the browser companion or outbound check-in assistant')
    args = parser.parse_args()
    load_env()
    if not os.environ.get('VAPI_PRIVATE_API_KEY'):
        raise SystemExit('Set server-only VAPI_PRIVATE_API_KEY in .env before running this command.')
    id_env = 'VAPI_CHECKIN_ASSISTANT_ID' if args.kind=='checkin' else 'VAPI_ASSISTANT_ID'
    assistant_id = os.environ.get(id_env)
    if args.create_assistant or args.update_assistant:
        required = ['APP_ORIGIN','VAPI_CREDENTIAL_ID','VAPI_VOICE_ID']
        if not all(os.environ.get(key) for key in required):
            raise SystemExit('Set APP_ORIGIN, VAPI_CREDENTIAL_ID, VAPI_VOICE_ID first. Create the saved bearer credential in Vapi as described in docs/voice.md.')
        if not os.environ['APP_ORIGIN'].startswith('https://'):
            raise SystemExit('APP_ORIGIN must use HTTPS for the saved webhook.')
        if args.create_assistant and assistant_id:
            raise SystemExit(id_env+' already exists. Use default validation or explicit --update-assistant.')
        if args.update_assistant and not assistant_id:
            raise SystemExit('--update-assistant requires '+id_env+'.')
        config = json.loads(subprocess.check_output([sys.executable, str(ROOT/('config/voice/build_checkin_assistant.py' if args.kind=='checkin' else 'config/voice/build_assistant.py'))], env=os.environ))
        assistant = request('POST' if args.create_assistant else 'PATCH', '/assistant' + ('' if args.create_assistant else '/' + assistant_id), config)
        assistant_id = assistant['id']
        print('Saved assistant id: ' + assistant_id)
        print('Set '+id_env+' to this value in your server environment.')
    if not assistant_id:
        raise SystemExit('Set '+id_env+' to inspect an existing saved assistant, or use explicit --create-assistant.')
    # UUID validation prevents paths supplied through configuration from changing endpoint.
    from uuid import UUID
    try:
        UUID(assistant_id)
    except ValueError:
        raise SystemExit(id_env+' must be a UUID.')
    validate(request('GET', '/assistant/' + assistant_id), args.kind)

if __name__ == '__main__':
    main()
