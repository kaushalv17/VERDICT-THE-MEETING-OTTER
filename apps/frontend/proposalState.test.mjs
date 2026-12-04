import test from 'node:test';
import assert from 'node:assert/strict';
import {proposalContentFingerprint, reviewFingerprint} from './src/proposalState.ts';
const proposal={version_id:'v1',text:'Review plan',kind:'commitment',owner:'Asha',deadline:'Tuesday',status:'assigned',events:[{id:'1',kind:'action',text:'Asha will review the plan.',citations:[{quote:'Asha will review the plan.'}],human_review_status:'unreviewed'}]};
test('approval changes review state without changing proposal content',()=>{const approved=structuredClone(proposal);approved.events[0].human_review_status='approved';assert.equal(proposalContentFingerprint(proposal),proposalContentFingerprint(approved));assert.notEqual(reviewFingerprint(proposal),reviewFingerprint(approved))});
test('content, evidence and transcript revision changes invalidate proposal',()=>{for(const mutate of [p=>p.owner='Ben',p=>p.events[0].citations[0].quote='changed',p=>p.version_id='v2']){const changed=structuredClone(proposal);mutate(changed);assert.notEqual(proposalContentFingerprint(proposal),proposalContentFingerprint(changed))}});
