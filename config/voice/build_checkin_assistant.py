"""Print the saved outbound check-in assistant configuration, without secrets."""
import json
import os
from pathlib import Path
root=Path(__file__).resolve().parent

def tool(name,description,properties,required):
    return {'type':'function','function':{'name':name,'description':description,'parameters':{'type':'object','properties':properties,'required':required,'additionalProperties':False}}}

answer={'type':'object','properties':{
    'status':{'type':'string','enum':['measured','not_measured','unsure','taken','missed','yes','no']},
    'systolic':{'type':'number'},'diastolic':{'type':'number'},'value':{'type':'number'},
    'reading_context':{'type':'string','enum':['fasting','after_meal','random']},'unit':{'type':'string','enum':['mg/dL','mmol/L','mmHg']},'minutes':{'type':'number'},'note':{'type':'string'}},'required':['status'],'additionalProperties':False}
tools=[tool('get_checkin_context','Get the authorized call context. Health questions are withheld until the parent agrees.',{},[]),
       tool('begin_checkin','Record the intended parent’s explicit identity confirmation and agreement to this call.',{'identity_confirmed':{'type':'boolean'},'parent_agreed':{'type':'boolean'}},['identity_confirmed','parent_agreed']),
       tool('prepare_checkin_answer','Draft/correct an answer to a configured question; read it back and ask for confirmation.',{'question_id':{'type':'string'},'answer':answer},['question_id','answer']),
       tool('confirm_checkin_answer','Save the exact draft version after the parent explicitly confirms the read-back.',{'question_id':{'type':'string'},'version':{'type':'integer'}},['question_id','version']),
       {'type':'endCall'}]
config={'name':'Saath — scheduled parent check-in','firstMessage':'Namaste, main Saath hoon, aapke parivaar ka automated check-in assistant. Kya abhi baat karna theek rahega?',
        'model':{'provider':'openai','model':os.getenv('VAPI_MODEL','gpt-4o'),'messages':[{'role':'system','content':(root/'checkin-instructions.txt').read_text()}],'tools':tools},
        'transcriber':{'provider':'deepgram','model':'nova-3','language':'multi'},
        'voice':{'provider':'11labs','voiceId':os.getenv('VAPI_VOICE_ID','YOUR_TESTED_HINDI_VOICE_ID'),'model':'eleven_flash_v2_5'},
        'server':{'url':os.getenv('APP_ORIGIN','https://YOUR-SAATH-APP.example').rstrip('/')+'/api/voice/webhook','credentialId':os.getenv('VAPI_CREDENTIAL_ID','YOUR_SAVED_BEARER_CREDENTIAL_ID')},
        'serverMessages':['tool-calls','status-update','end-of-call-report'],'maxDurationSeconds':600,
        'artifactPlan':{'recordingEnabled':False},'transportConfigurations':[{'provider':'twilio','timeout':30,'record':False}]}
print(json.dumps(config,ensure_ascii=False,indent=2))
