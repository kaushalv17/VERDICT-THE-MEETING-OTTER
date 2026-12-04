type SourceEvent = {id:string;kind:string;event_type?:string;text:string;human_review_status?:string;citations?:{quote:string}[]};
type FingerprintProposal = {version_id:string;text:string;kind:string;owner:string|null;deadline:string|null;status:string;events:SourceEvent[]};
export function proposalContentFingerprint(p:FingerprintProposal){return JSON.stringify([p.version_id,p.text,p.kind,p.owner,p.deadline,p.status,p.events.map(e=>[e.id,e.kind,e.event_type,e.text,e.citations])])}
export function reviewFingerprint(p:FingerprintProposal){return JSON.stringify(p.events.map(e=>[e.id,e.human_review_status]))}
