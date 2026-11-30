"""Print a secret-free saved Vapi assistant configuration; does not contact Vapi."""
import json
import os
from pathlib import Path

root = Path(__file__).resolve().parent
origin = os.environ.get('APP_ORIGIN', 'https://YOUR-SAATH-APP.example').rstrip('/')
config = {
    'name': 'Saath — Hindi family care demo',
    'firstMessage': 'Namaste, main Saath hoon. Aap dawai ke baare mein batana chahenge, ya kisi aur madad ki zarurat hai?',
    'model': {'provider': 'openai', 'model': os.environ.get('VAPI_MODEL', 'gpt-4o'),
              'messages': [{'role': 'system', 'content': (root/'instructions.txt').read_text()}],
              'tools': json.loads((root/'tools.json').read_text())},
    'transcriber': {'provider': 'deepgram', 'model': 'nova-3', 'language': 'multi'},
    'voice': {'provider': '11labs', 'voiceId': os.environ.get('VAPI_VOICE_ID', 'YOUR_TESTED_HINDI_VOICE_ID'), 'model': 'eleven_flash_v2_5'},
    'server': {'url': origin + '/api/voice/webhook', 'credentialId': os.environ.get('VAPI_CREDENTIAL_ID', 'YOUR_SAVED_BEARER_CREDENTIAL_ID')},
    'serverMessages': ['tool-calls'],
    'clientMessages': ['transcript', 'speech-update'],
    'startSpeakingPlan': {'waitSeconds': 0.6, 'transcriptionEndpointingPlan': {'onPunctuationSeconds': 0.5, 'onNoPunctuationSeconds': 1.5, 'onNumberSeconds': 0.8}},
    'stopSpeakingPlan': {'numWords': 0, 'voiceSeconds': 0.3, 'backoffSeconds': 1.0},
}
print(json.dumps(config, ensure_ascii=False, indent=2))
