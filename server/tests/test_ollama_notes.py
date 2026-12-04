import json
import sys
from pathlib import Path
from types import SimpleNamespace
import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from receipts.evidence import LineRevision
from receipts import ollama_notes


@pytest.mark.asyncio
async def test_versioned_reopening_pass_keeps_evidence_and_does_not_promote_proposals(monkeypatch):
    async def legacy(lines, *, client, diagnostics, coverage=False): return []
    monkeypatch.setattr(ollama_notes,'extract',legacy)
    text='We should reopen the inventory audit.'
    lines=[LineRevision('l1',1,text,0,1000)]
    calls=[]
    async def handler(request):
        body=json.loads(request.content); calls.append(body)
        return httpx.Response(200,json={'response':json.dumps({'events':[{'source_ids':['S1'],'task_reference':'inventory audit','interpretation':'reopened','text':'Reopen inventory audit'}]}),'done_reason':'stop'})
    diagnostics=[]
    async with httpx.AsyncClient(base_url='http://local',transport=httpx.MockTransport(handler)) as client:
        claims=await ollama_notes.extract_v2(lines,client=client,diagnostics=diagnostics)
    assert len(calls)==1 and calls[0]['format']==ollama_notes.ReopeningEvents.model_json_schema()
    assert claims[0]['kind']=='proposal' and claims[0]['event_type']=='reopening_reopened'
    assert claims[0]['citations'][0].quote==text and claims[0]['human_review_status']=='unreviewed'
    assert diagnostics[0]['contract']=='reopening-2'


@pytest.mark.parametrize('quote,interpretation,expected',[
    ('Reopen the customer support investigation.','reopened','reopening'),
    ('We propose reopening the support investigation.','proposed','proposal'),
    ('We rejected reopening the support investigation.','rejected','proposal'),
    ('If needed, reopen the support investigation.','reopened','proposal'),
    ('Reopen the support investigation as a new task.','new_task','proposal'),
])
def test_reopening_classifications_remain_evidence_backed_suggestions(quote,interpretation,expected):
    sentences=ollama_notes.sentence_context([LineRevision('L',1,quote,0,1000)])
    event=ollama_notes.ReopeningEvent(source_ids=['S1'],task_reference='support investigation',interpretation=interpretation,text='Reopen support investigation')
    claim,reason=ollama_notes.reopening_candidate(event,sentences)
    assert reason is None and claim['kind']==expected and claim['human_review_status']=='unreviewed'
    assert claim['citations'][0].quote==quote

@pytest.mark.asyncio
async def test_typed_events_and_adjacent_source_offsets(monkeypatch):
    monkeypatch.setattr(ollama_notes.psutil, 'virtual_memory', lambda: SimpleNamespace(available=2 * 1024**3))
    calls = []
    async def handler(request):
        body = json.loads(request.content); calls.append(body)
        assert body['think'] is False and body['format']['properties']
        events = [dict(kind='assignment', text='Complete authentication API', owner='Rahul', deadline='Friday', source_ids=['S1']), dict(kind='assignment', text='Complete unrelated work', owner='Maya', deadline=None, source_ids=['S1'])]
        return httpx.Response(200, json={'response':json.dumps({'events':events}), 'done_reason':'stop', 'eval_count':42})
    diagnostics=[]
    async with httpx.AsyncClient(base_url='http://127.0.0.1:11434', transport=httpx.MockTransport(handler)) as client:
        result=await ollama_notes.extract([LineRevision('L1',1,'Rahul will complete',0,100),LineRevision('L2',1,'the authentication API by Friday.',100,200)],client=client,diagnostics=diagnostics)
    assert len(calls)==1 and len(result)==1
    assert [c.quote for c in result[0]['citations']]==['Rahul will complete','the authentication API by Friday.']
    assert result[0]['status']=='assigned' and result[0]['human_review_status']=='unreviewed'
    assert any(d.get('reason')=='Unsupported owner' for d in diagnostics)
    assert diagnostics[0]['eval_count']==42

@pytest.mark.asyncio
async def test_truncated_output_fails_after_retry(monkeypatch):
    monkeypatch.setattr(ollama_notes.psutil,'virtual_memory',lambda:SimpleNamespace(available=2*1024**3))
    async def handler(request): return httpx.Response(200,json={'response':'{}','done_reason':'length'})
    async with httpx.AsyncClient(base_url='http://127.0.0.1:11434',transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RuntimeError,match='failed after retry'):
            await ollama_notes.extract([LineRevision('L1',1,'hello',0,100)],client=client)

def test_windows_overlap_and_cover_synthetic_conversation():
    fixture=json.loads((Path(__file__).parent/'fixtures'/'synthetic_split_sentence.json').read_text(encoding='utf-8-sig'))
    lines=[LineRevision(str(i),1,text,i,i+1) for i,text in enumerate(fixture['lines']*5)]
    windows=ollama_notes.assemble_windows(lines,limit=200)
    assert {l.line_id for w in windows for l in w}=={l.line_id for l in lines}
    assert all(a[-1]==b[0] for a,b in zip(windows,windows[1:]))

def test_greeting_and_unknown_assignment_are_not_assigned():
    lines=[LineRevision('L1',1,'Good morning everyone.',0,100)]
    sentences=ollama_notes.sentence_context(lines)
    event=ollama_notes.Assignment(task='Good morning everyone',owner=None,deadline=None,assignment_status='assigned',personal_acceptance='unknown',source_ids=['S1'])
    assert ollama_notes._candidate(event,sentences,'assignments')[0] is None


def test_reconciliation_keeps_distinct_event_types_from_same_source():
    citation={'line_id':'L1','start_char':0,'end_char':3,'quote':'one'}
    event={'kind':'action','event_type':'request','text':'Review audit','citations':[citation]}
    other={**event,'event_type':'assignment'}
    assert len(ollama_notes.reconcile([event,event,other]))==2

@pytest.mark.asyncio
async def test_memory_guard_blocks_requests(monkeypatch):
    monkeypatch.setattr(ollama_notes.psutil,'virtual_memory',lambda:SimpleNamespace(available=0))
    with pytest.raises(RuntimeError,match='Insufficient free RAM'):
        await ollama_notes.extract([LineRevision('L1',1,'hello',0,100)])


def test_verifier_rejects_speculation_and_marks_quote_ambiguous():
    line = LineRevision('A', 1, 'We might consider Kubernetes; no final decision has been made.', 0, 100)
    sentences = ollama_notes.sentence_context([line])
    event = ollama_notes.Decision(title='Cluster', decision_statement='Use Kubernetes', lifecycle_status='accepted', alternatives_rejected=[], review_status='review_required', source_ids=['S1'])
    claim, reason = ollama_notes._candidate(event, sentences, 'decisions')
    assert reason is None
    assert ollama_notes.verify_candidate(claim)[0] == 'unsupported'
    claim['status'] = 'proposed'
    assert ollama_notes.verify_candidate(claim)[0] == 'ambiguous'


@pytest.mark.parametrize('text,kind', [
    ('Okay, thank you.', 'assignment'),
    ('Today we are reviewing the release plan.', 'decision'),
])
def test_context_and_decision_misrouting_are_not_actionable(text, kind):
    line = LineRevision('L', 1, text, 0, 100)
    event = ollama_notes.RoutedEvent(kind=kind, text=text, source_ids=['S1'])
    claim, reason = ollama_notes.routed_candidate(event, ollama_notes.sentence_context([line]))
    assert reason is None
    assert ollama_notes.verify_candidate(claim)[0] == 'unsupported'


def test_affirmative_decision_recovery_does_not_promote_hypotheticals():
    def route(text):
        sentence=ollama_notes.sentence_context([LineRevision('L',1,text,0,100)])
        return ollama_notes.routed_candidate(ollama_notes.RoutedEvent(kind='assignment',text='Use the new database',source_ids=['S1']),sentence)[0]
    assert route('We have decided to use the new database.')['kind']=='decision'
    assert route('If we decided to use the new database, we would need a plan.')['kind']=='action'


def test_actual_fixture_reconstructs_split_sentence_with_exact_sources():
    path=Path(__file__).resolve().parents[2]/'private-evaluation'/'verdict_3_actual.json'
    if not path.exists(): pytest.skip('Private retained transcript fixture not provided')
    fixture = json.loads(path.read_text(encoding='utf-8'))
    lines = [LineRevision(str(i), 1, text, i, i+1) for i, text in enumerate(fixture['lines'])]
    sentence = next(s for s in ollama_notes.sentence_context(lines) if 'Instant of' in s['text'])
    assert sentence['text'].startswith('We have decided to use PostgreSQL')
    assert len(sentence['spans']) == 2
    assert all(line.text[start:end] for line, start, end in sentence['spans'])


def test_synthetic_fixture_reconstructs_split_sentence():
    fixture=json.loads((Path(__file__).parent/'fixtures'/'synthetic_split_sentence.json').read_text(encoding='utf-8-sig'))
    lines=[LineRevision(str(i),1,text,i,i+1) for i,text in enumerate(fixture['lines'])]
    sentence=next(s for s in ollama_notes.sentence_context(lines) if 'appointment calendar' in s['text'])
    assert sentence['text'].startswith('The team agreed to use') and len(sentence['spans'])==2


@pytest.mark.asyncio
async def test_empty_classification_and_unsupported_field(monkeypatch):
    monkeypatch.setattr(ollama_notes.psutil, 'virtual_memory', lambda: SimpleNamespace(available=2 * 1024**3))
    async def handler(request):
        return httpx.Response(200, json={'response': '{"events": []}', 'done_reason': 'stop'})
    async with httpx.AsyncClient(base_url='http://127.0.0.1:11434', transport=httpx.MockTransport(handler)) as client:
        assert await ollama_notes.extract([LineRevision('L', 1, 'Good morning, everyone.', 0, 100)], client=client) == []
    sentences = ollama_notes.sentence_context([LineRevision('L', 1, 'We will consider this next week.', 0, 100)])
    event = ollama_notes.RoutedEvent(kind='deadline_revision', text='Change the delivery date', deadline='Friday', source_ids=['S1'])
    assert ollama_notes.routed_candidate(event, sentences)[1] == 'Unsupported deadline'

@pytest.mark.asyncio
async def test_observed_empty_response_gets_focused_retry(monkeypatch):
    monkeypatch.setattr(ollama_notes.psutil, 'virtual_memory', lambda: SimpleNamespace(available=2 * 1024**3))
    calls = []
    async def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        response = '{"events": []}' if len(calls) == 1 else json.dumps({'events': [{'kind':'assignment', 'text':'Complete authentication API', 'owner':'Rahul', 'deadline':'Friday', 'source_ids':['S1']}]})
        return httpx.Response(200, json={'response':response, 'done_reason':'stop', 'prompt_eval_count':336, 'eval_count':6})
    diagnostics = []
    async with httpx.AsyncClient(base_url='http://127.0.0.1:11434', transport=httpx.MockTransport(handler)) as client:
        claims = await ollama_notes.extract([LineRevision('L', 1, 'Rahul will complete the authentication API by Friday.', 0, 100)], client=client, diagnostics=diagnostics)
    assert len(calls) == 2 and len(claims) == 1
    assert claims[0]['verification']['outcome'] == 'ambiguous'
    assert diagnostics[0]['raw_response'] == '{"events": []}'
    assert diagnostics[1]['pass'] == 'focused_empty_retry'

@pytest.mark.asyncio
async def test_repeated_suspicious_empty_is_not_success(monkeypatch):
    monkeypatch.setattr(ollama_notes.psutil, 'virtual_memory', lambda: SimpleNamespace(available=2 * 1024**3))
    async def handler(request):
        return httpx.Response(200, json={'response':'{"events": []}', 'done_reason':'stop'})
    async with httpx.AsyncClient(base_url='http://127.0.0.1:11434', transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RuntimeError, match='conversational signals'):
            await ollama_notes.extract([LineRevision('L', 1, 'The work is still pending.', 0, 100)], client=client)


@pytest.mark.asyncio
async def test_omitted_assignment_fields_receive_one_source_checked_repair(monkeypatch):
    monkeypatch.setattr(ollama_notes.psutil,'virtual_memory',lambda:SimpleNamespace(available=2*1024**3))
    calls=[]
    async def handler(request):
        calls.append(json.loads(request.content))
        data={'events':[{'kind':'assignment','text':'Complete authentication API','source_ids':['S1']}]} if len(calls)==1 else {'repairs':[{'event_index':0,'owner':'Rahul','deadline':'Friday'}]}
        return httpx.Response(200,json={'response':json.dumps(data),'done_reason':'stop'})
    async with httpx.AsyncClient(base_url='http://127.0.0.1:11434',transport=httpx.MockTransport(handler)) as client:
        claims=await ollama_notes.extract([LineRevision('L',1,'Rahul will complete the authentication API by Friday.',0,100)],client=client)
    assert len(calls)==2 and claims[0]['owner']=='Rahul' and claims[0]['deadline']=='Friday'
    assert claims[0]['event']['personal_acceptance']=='unknown'


@pytest.mark.asyncio
async def test_field_repair_cannot_invent_owner(monkeypatch):
    monkeypatch.setattr(ollama_notes.psutil,'virtual_memory',lambda:SimpleNamespace(available=2*1024**3))
    calls=[]
    async def handler(request):
        calls.append(1)
        data={'events':[{'kind':'assignment','text':'Finish the release plan','source_ids':['S1']}]} if len(calls)==1 else {'repairs':[{'event_index':0,'owner':'Maya','deadline':'Tuesday'}]}
        return httpx.Response(200,json={'response':json.dumps(data),'done_reason':'stop'})
    async with httpx.AsyncClient(base_url='http://127.0.0.1:11434',transport=httpx.MockTransport(handler)) as client:
        claims=await ollama_notes.extract([LineRevision('L',1,'Rahul will finish the release plan by Friday.',0,100)],client=client)
    assert len(calls)==2 and claims[0]['owner'] is None and claims[0]['deadline'] is None


def test_model_admission_can_only_strengthen_existing_guard(monkeypatch):
    monkeypatch.setenv('VERDICT_NOTES_MIN_FREE_MIB','200')
    monkeypatch.setattr(ollama_notes.psutil,'virtual_memory',lambda:SimpleNamespace(available=1000*1024**2))
    with pytest.raises(RuntimeError,match='Insufficient free RAM'): ollama_notes.notes_admission()
    monkeypatch.setenv('VERDICT_NOTES_MIN_FREE_MIB','4096')
    monkeypatch.setattr(ollama_notes.psutil,'virtual_memory',lambda:SimpleNamespace(available=2000*1024**2))
    with pytest.raises(RuntimeError,match='Insufficient free RAM'): ollama_notes.notes_admission()

@pytest.mark.asyncio
async def test_typed_events_produce_reviewable_lifecycle_suggestion(monkeypatch):
    from receipts.reconciliation import propose
    monkeypatch.setattr(ollama_notes.psutil,'virtual_memory',lambda:SimpleNamespace(available=2*1024**3))
    events=[{'source_ids':['S1'],'kind':'request','text':'Prepare release notes','task_reference':'prepare release notes','owner':'Mira','deadline':'Tuesday'},
            {'source_ids':['S2'],'kind':'acceptance','text':'Accept release notes responsibility','task_reference':'prepare release notes'},
            {'source_ids':['S3'],'kind':'deadline_revision','text':'Change release notes deadline','task_reference':'prepare release notes','deadline':'Thursday'}]
    async def handler(request):
        return httpx.Response(200,json={'response':json.dumps({'events':events}),'done_reason':'stop'})
    lines=[LineRevision('a',1,'Mira, can you prepare release notes by Tuesday?',0,100),LineRevision('b',1,'I accept the responsibility.',100,200),LineRevision('c',1,'Move the release notes deadline to Thursday.',200,300)]
    async with httpx.AsyncClient(base_url='http://127.0.0.1:11434',transport=httpx.MockTransport(handler)) as client:
        claims=await ollama_notes.extract(lines,client=client)
    for i,c in enumerate(claims): c['id']=str(i)
    groups=propose(claims,'version')
    assert len(groups)==1 and groups[0]['owner']=='Mira' and groups[0]['deadline']=='Thursday'
    assert len(groups[0]['events'])==3 and groups[0]['personal_acceptance']=='unknown'
    assert all(c['citation_valid'] for c in claims)

def test_deadline_acceptance_is_not_a_strategic_decision():
    text='I accept the new deadline and will deliver the report by Monday.'
    sentences=ollama_notes.sentence_context([LineRevision('L',1,text,0,100)])
    event=ollama_notes.RoutedEvent(kind='decision',text=text,source_ids=['S1'])
    claim,reason=ollama_notes.routed_candidate(event,sentences)
    assert reason is None and claim['event_type']=='deadline_acceptance'


def test_confirmed_decision_recovers_incorrect_proposed_status():
    text='We have decided to use the new release process.'
    sentences=ollama_notes.sentence_context([LineRevision('L',1,text,0,100)])
    event=ollama_notes.RoutedEvent(kind='decision',text=text,status='proposed',source_ids=['S1'])
    claim,reason=ollama_notes.routed_candidate(event,sentences)
    assert reason is None and claim['status']=='accepted'

def test_history_and_transfer_recovery_keep_hypotheticals_unpromoted():
    def route(text, kind):
        sentences=ollama_notes.sentence_context([LineRevision('L',1,text,0,100)])
        return ollama_notes.routed_candidate(ollama_notes.RoutedEvent(kind=kind,text=text,source_ids=['S1']),sentences)[0]
    history=route('Lee was originally responsible for usability testing.','context')
    assert history['event_type']=='historical_ownership' and history['previous_owner']=='Lee'
    assert route('I suggest transferring the task to Sam.','proposal')['event_type']=='ownership_proposal'
    assert route('Sam will now handle usability testing.','assignment')['event_type']=='ownership_confirmation'
    assert route('If Sam will now handle usability testing, we need a plan.','assignment')['event_type']=='assignment'

@pytest.mark.asyncio
async def test_coverage_recovery_checks_unrepresented_sources_with_context(monkeypatch):
    monkeypatch.setattr(ollama_notes, 'notes_admission', lambda: None)
    lines = [LineRevision('a',1,'We decided to use the local venue.',0,1000),
             LineRevision('b',1,'We rejected the proposal to cancel the session.',1000,2000)]
    responses = [
        {'events':[{'source_ids':['S1'],'kind':'decision','text':'Use the local venue','status':'accepted'}]},
        {'events':[{'source_ids':['S2'],'kind':'rejection','text':'Reject cancellation of the session'}]},
    ]
    requests=[]; diagnostics=[]
    async def handler(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200,json={'response':json.dumps(responses.pop(0)),'done_reason':'stop'})
    async with httpx.AsyncClient(base_url='http://local',transport=httpx.MockTransport(handler)) as client:
        claims=await ollama_notes.extract(lines,client=client,diagnostics=diagnostics,coverage=True)
    assert [x['event_type'] for x in claims] == ['decision','rejection']
    assert len(requests)==2
    assert 'S1' in requests[1]['prompt'] and 'S2' in requests[1]['prompt']
    assert any(d.get('pass')=='coverage_recovery' and d['target_ids']==['S2'] for d in diagnostics)

@pytest.mark.asyncio
async def test_coverage_empty_response_does_not_invent_event(monkeypatch):
    monkeypatch.setattr(ollama_notes, 'notes_admission', lambda: None)
    lines=[LineRevision('a',1,'If approved, we might reject the plan.',0,1000)]
    calls=[]
    async def handler(request):
        calls.append(1)
        return httpx.Response(200,json={'response':'{"events":[]}','done_reason':'stop'})
    async with httpx.AsyncClient(base_url='http://local',transport=httpx.MockTransport(handler)) as client:
        claims=await ollama_notes.extract(lines,client=client,diagnostics=[],coverage=True)
    assert claims == [] and len(calls)==2

@pytest.mark.asyncio
async def test_unsupported_deadline_does_not_discard_supported_assignment(monkeypatch):
    monkeypatch.setattr(ollama_notes, 'notes_admission', lambda: None)
    lines=[LineRevision('a',1,'Mira will prepare the display.',0,1000)]
    async def handler(request):
        return httpx.Response(200,json={'response':json.dumps({'events':[{'source_ids':['S1'],'kind':'assignment','text':'Prepare the display','owner':'Mira','deadline':'tomorrow'}]}),'done_reason':'stop'})
    diagnostics=[]
    async with httpx.AsyncClient(base_url='http://local',transport=httpx.MockTransport(handler)) as client:
        claims=await ollama_notes.extract(lines,client=client,diagnostics=diagnostics,coverage=True)
    assert len(claims)==1 and claims[0]['owner']=='Mira' and claims[0]['deadline'] is None
    assert any(d.get('outcome')=='cleared_unsupported_fields' and d['fields']==['deadline'] for d in diagnostics)

@pytest.mark.asyncio
async def test_recovery_checks_partially_represented_compound_sentence(monkeypatch):
    monkeypatch.setattr(ollama_notes,'notes_admission',lambda:None)
    quote='Neha will finish testing by Monday, and Arjun will prepare the deployment checklist by Wednesday.'
    responses=[{'events':[{'kind':'assignment','text':'Finish testing work','owner':'Neha','deadline':'Monday','source_ids':['S1']}]},
               {'events':[{'kind':'assignment','text':'Prepare deployment checklist','owner':'Arjun','deadline':'Wednesday','source_ids':['S1']}]}]
    calls=[];diagnostics=[]
    async def handler(request):
        calls.append(json.loads(request.content));return httpx.Response(200,json={'response':json.dumps(responses.pop(0)),'done_reason':'stop'})
    async with httpx.AsyncClient(base_url='http://local',transport=httpx.MockTransport(handler)) as client:
        claims=await ollama_notes.extract([LineRevision('L',1,quote,0,1000)],client=client,diagnostics=diagnostics,coverage=True)
    assert len(calls)==2 and {(c['owner'],c['deadline']) for c in claims}=={('Neha','Monday'),('Arjun','Wednesday')}
    assert all(c['citations'][0].quote==quote for c in claims)
    assert any(d.get('pass')=='coverage_recovery' and d['target_ids']==['S1'] for d in diagnostics)


def test_deadline_field_rejects_unrelated_meeting_or_other_owner_clause():
    def conflict(text,owner,value):
        return ollama_notes._deadline_conflict(ollama_notes.RoutedEvent(kind='assignment',text='Prepare the report',owner=owner,deadline=value,source_ids=['S1']),text)
    assert conflict('Mina will prepare the report and the meeting is on Tuesday.','Mina','Tuesday')
    assert conflict('Mina will prepare the report and Ravi will test the release by Friday.','Mina','Friday')
    assert conflict('Mina will prepare the report; it takes 3 days.','Mina','3 days')
    assert conflict('Mina will prepare the report by next Tuesday.','Mina','next Tuesday') is None


def test_compound_decision_does_not_reclassify_assignment():
    text='We decided to use the new process and Nila will prepare the launch checklist.'
    source=ollama_notes.sentence_context([LineRevision('L',1,text,0,100)])
    event=ollama_notes.RoutedEvent(kind='assignment',text='Prepare launch checklist',owner='Nila',source_ids=['S1'])
    claim,reason=ollama_notes.routed_candidate(event,source)
    assert reason is None and claim['event_type']=='assignment'
    assert ollama_notes.verify_candidate(claim)[0]!='unsupported'


def test_named_deadline_revision_repairs_misclassified_candidate():
    text='We have agreed to move the authentication API deadline from Friday to Monday.'
    sentences=ollama_notes.sentence_context([LineRevision('L',1,text,0,100)])
    event=ollama_notes.RoutedEvent(kind='unresolved',text='Deadline change',source_ids=['S1'])
    claim,reason=ollama_notes.routed_candidate(event,sentences)
    assert reason is None and claim['event_type']=='deadline_revision'
    assert claim['task_reference'].lower()=='authentication api' and claim['deadline']=='Monday'


def test_rejected_deadline_move_is_not_reclassified():
    text='We rejected the proposal to move the authentication API deadline from Friday to Monday.'
    sentences=ollama_notes.sentence_context([LineRevision('L',1,text,0,100)])
    event=ollama_notes.RoutedEvent(kind='unresolved',text='Deadline change',source_ids=['S1'])
    claim,reason=ollama_notes.routed_candidate(event,sentences)
    assert reason is None and claim['event_type']=='unresolved'
