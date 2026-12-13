"""AgentHub v0.3: serial controller, independently executed workers, content-addressed cache."""
import argparse, hashlib, html, json, os, re, shlex, subprocess, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from worker import dump, read, NoRedirect
VERSION='0.3'
HERE=Path(__file__).resolve().parent
HOST='https://control.green.us-east-1.aws.prod.archil.com'

def api(path, key, body=None):
    req=urllib.request.Request(HOST+path,data=None if body is None else json.dumps(body).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=40) as r: obj=json.loads(r.read(1000000))
    if obj.get('success') is not True or not isinstance(obj.get('data'),dict): raise RuntimeError('Archil API unsuccessful')
    return obj['data']

def free_guard(info):
    if os.environ.get('AGENTHUB_ALLOW_DEVELOPER')=='1' and info.get('plan')=='developer' and info.get('subscriptionStatus')=='active' and not info.get('paymentHealth',{}).get('openInvoiceId'):
        print('Developer plan allowed by owner opt-in (prepaid promo credit); no open invoice',flush=True);return 'developer'
    if info.get('plan')!='free' or info.get('hasPendingUpdate') is not False or info.get('paymentHealth',{}).get('hasDefaultPaymentMethod') is not False or info.get('paymentHealth',{}).get('openInvoiceId'):
        raise RuntimeError('Free/no-card/no-pending-upgrade account not confirmed; stop')
    return 'free'

def archil_connection(name):
    key=os.environ.get('ARCHIL_API_KEY')
    if not key: raise RuntimeError('ARCHIL_API_KEY absent; no cloud test performed')
    if os.environ.get('ARCHIL_REGION','aws-us-east-1')!='aws-us-east-1': raise RuntimeError('This release supports aws-us-east-1 only')
    plan=free_guard(api('/api/billing/subscription',key))
    if plan=='free': print('Verified account: Free, no default payment method, no pending update',flush=True)
    import archil
    archil.configure(api_key=key,region='aws-us-east-1')
    disk_id=os.environ.get('ARCHIL_DISK_ID')
    if not disk_id:
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',name): raise ValueError('Invalid disk name')
        disk_id=api('/api/disks',key,{'name':name})['diskId']
    if not re.fullmatch(r'dsk-[A-Za-z0-9_-]+',disk_id): raise ValueError('Invalid disk ID')
    print('Archil disk ID: '+disk_id,flush=True)
    return archil.get_disk(disk_id)

def timed(command, seconds, env=None):
    try: subprocess.run(command,check=True,timeout=seconds,env=env)
    except subprocess.TimeoutExpired: raise RuntimeError('Worker timeout; no automatic retry') from None

def model_env(mode):
    if mode!='llm': return {}
    if os.environ.get('AGENTHUB_FREE_MODEL_CONFIRMED')!='1': raise RuntimeError('Confirm an already-authorized zero-cost, hard-capped model before LLM mode')
    result={k:os.environ.get(k,'') for k in ['MODEL','OPENAI_API_KEY','OPENAI_BASE_URL']}
    if not all(result.values()): raise RuntimeError('Explicit model variables missing')
    return result

def digest(data,mode,asof,model):
    parts=[VERSION,mode,asof,model.get('MODEL',''),model.get('OPENAI_BASE_URL',''),hashlib.sha256((HERE/'worker.py').read_bytes()).hexdigest(),hashlib.sha256(data).hexdigest()]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()

def remote_exec(disk, cmd, env, timeout):
    if os.environ.get('ARCHIL_NO_STREAM')=='1':
        # The non-streaming exec API ignores `env`. Model variables are then passed inline only with explicit opt-in.
        if env:
            if os.environ.get('ARCHIL_INLINE_ENV')!='1': raise RuntimeError('Non-streaming exec drops env; set ARCHIL_INLINE_ENV=1 to pass model variables inline')
            cmd='env '+' '.join(k+'='+shlex.quote(v) for k,v in env.items())+' '+cmd
        result=disk.exec(cmd,base_image='python:3.11',timeout_seconds=timeout)
    else:
        proc=disk.exec(cmd,stream=True,base_image='python:3.11',env=env,timeout_seconds=timeout); result=proc.wait()
    if result.exit_code!=0 and os.environ.get('AGENTHUB_DEBUG')=='1':
        err=(str(getattr(result,'stdout','') or '')+' | '+str(getattr(result,'stderr','') or ''))[-1500:]
        for v in env.values(): err=err.replace(v,'REDACTED') if v else err
        print('worker output (redacted):',err,flush=True)
    if result.exit_code!=0: raise RuntimeError('Archil worker failed; check private execution logs without sharing secrets')
    # Never dump provider stderr or environment variables to public logs.
    return result

def report(out, job, backend, mode, asof, events):
    ex=read(out/'extracted.json'); rev=read(out/'review.json')
    if rev['handoff_sha256']!=hashlib.sha256((out/'extracted.json').read_bytes()).hexdigest(): raise RuntimeError('Handoff digest mismatch')
    result={'task_id':job,'backend':backend,'mode':mode,'as_of':asof,'events':events,'extract':ex,'review':rev}
    dump(out/'status.json',result)
    text=['# AgentHub opportunity report',f'Backend: {backend}; mode: {mode}; as of {asof}', 'Source claims are unverified. No applications or transactions were made.','']
    for item in rev['decisions']:
        text.extend(['## '+item['name'],'Deadline: '+item['deadline'],'Source: '+item['source'],'Flags: '+('; '.join(item['flags']) or 'None detected by rules'),item['next_action'],''])
    if rev['advice']: text.extend(['## Model suggestions (unverified)',rev['advice']])
    (out/'report.md').write_text('\n'.join(text),encoding='utf-8')
    esc=html.escape
    rows=''.join('<tr><td>'+esc(e['stage'])+'</td><td>'+esc(e['status'])+'</td><td>'+str(e['seconds'])+'</td></tr>' for e in events)
    cards=''.join('<article><h3>'+esc(i['name'])+'</h3><p>'+esc(i['deadline'])+'</p><p>'+esc('; '.join(i['flags']) or 'No rule flags')+'</p><p>'+esc(i['next_action'])+'</p></article>' for i in rev['decisions'])
    (out/'dashboard.html').write_text('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AgentHub OS</title><style>body{font:16px system-ui;background:#101823;color:#e5edf5;max-width:900px;margin:32px auto;padding:0 18px}article,section{background:#1b2939;padding:16px;border:1px solid #334659;border-radius:12px;margin:12px 0}small{color:#aabbd0}table{width:100%;text-align:left;border-collapse:collapse}td,th{padding:10px;border-bottom:1px solid #41536a}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>AgentHub OS</h1><small>Generated from the actual CLI run; snapshot, not live monitoring</small><section><b>'+esc(backend+' / '+mode)+'</b><p>Task '+esc(job)+'</p><p>As of '+esc(asof)+'</p><table><tr><th>Stage</th><th>Status</th><th>Seconds</th></tr>'+rows+'</table></section><h2>Opportunity review</h2>'+cards+'<section><h2>Worker evidence</h2><pre>'+esc(json.dumps({'extract':{k:ex[k] for k in ('worker','pid','seconds','model_usage')},'review':{k:rev[k] for k in ('worker','pid','seconds','model_usage')}},indent=2))+'</pre></section><p>Source claims not independently verified. No external actions.</p></html>',encoding='utf-8')
    return result

def run(a):
    start=time.monotonic(); data=Path(a.input).read_bytes(); data.decode('utf-8')
    if not 0<len(data)<=24000: raise ValueError('Input must be 1-24000 UTF-8 bytes')
    asof=a.as_of or datetime.now(timezone.utc).replace(second=0,microsecond=0).isoformat()
    if datetime.fromisoformat(asof).tzinfo is None: raise ValueError('as-of needs timezone')
    mode='mock' if a.mock else ('llm' if a.llm else 'rules'); backend='archil' if a.archil else 'local'; env=model_env(mode)
    if a.mock and a.archil: raise ValueError('Mock is local only; use --archil for real cloud rules')
    job=digest(data,mode,asof,env); out=Path(a.output)/backend/job;out.mkdir(parents=True,exist_ok=True)
    print(f'Run {job[:12]} | {backend} | {mode}',flush=True)
    events=[]
    if backend=='archil':
        disk=archil_connection(a.disk_name);prefix='agenthub-v03/'+job
        if not disk.object_exists(prefix+'/input.txt'): disk.put_object(prefix+'/input.txt',data)
        disk.put_object(prefix+'/worker.py',(HERE/'worker.py').read_bytes())
        for stage,file in [('extract','extracted.json'),('review','review.json')]:
            t=time.monotonic();cached=disk.object_exists(prefix+'/'+file)
            if not cached:
                cmd='python3 '+shlex.quote(prefix+'/worker.py')+' '+shlex.join([stage,prefix,mode,asof,backend])
                remote_exec(disk,cmd,env,a.timeout)
            blob=disk.get_object(prefix+'/'+file); (out/file).write_bytes(blob)
            events.append({'stage':stage,'status':'cache hit' if cached else 'committed','seconds':round(time.monotonic()-t,3)})
            print(events[-1],flush=True)
    else:
        (out/'input.txt').write_bytes(data)
        for stage,file in [('extract','extracted.json'),('review','review.json')]:
            t=time.monotonic();cached=(out/file).exists()
            if not cached: timed([sys.executable,str(HERE/'worker.py'),stage,str(out),mode,asof,backend],a.timeout,{**os.environ,**env})
            events.append({'stage':stage,'status':'cache hit' if cached else 'committed','seconds':round(time.monotonic()-t,3)})
            print(events[-1],flush=True)
    report(out,job,backend,mode,asof,events);print(f'Finished in {time.monotonic()-start:.3f}s. Report: {out}/report.md',flush=True)
    print('Dashboard: '+str(out/'dashboard.html'));return out

def main(argv=None):
    p=argparse.ArgumentParser();s=p.add_subparsers(dest='cmd',required=True);r=s.add_parser('run');r.add_argument('--input',default=str(HERE/'sample.txt'));r.add_argument('--output',default='runs');r.add_argument('--archil',action='store_true');m=r.add_mutually_exclusive_group();m.add_argument('--mock',action='store_true');m.add_argument('--llm',action='store_true');r.add_argument('--as-of');r.add_argument('--disk-name',default='agenthub-hackathon-v03');r.add_argument('--timeout',type=int,default=120,choices=range(1,281),metavar='1..280');v=s.add_parser('status');v.add_argument('run_dir');b=s.add_parser('check-free')
    a=p.parse_args(argv)
    try:
        if a.cmd=='run': run(a)
        elif a.cmd=='status': print(json.dumps(read(Path(a.run_dir)/'status.json'),ensure_ascii=False,indent=2))
        else:
            key=os.environ.get('ARCHIL_API_KEY');
            if not key: raise RuntimeError('ARCHIL_API_KEY absent; no cloud test performed')
            if os.environ.get('ARCHIL_REGION','aws-us-east-1')!='aws-us-east-1': raise RuntimeError('Only aws-us-east-1 supported')
            plan=free_guard(api('/api/billing/subscription',key));print('Confirmed Free / no default payment method / no pending update' if plan=='free' else 'Confirmed Developer (owner opt-in, prepaid credit) / no open invoice')
        return 0
    except Exception as e:
        # Never print full network/SDK exception bodies, which can contain secrets.
        print('STOP: '+(str(e) if isinstance(e,RuntimeError) and str(e).startswith(('Free/','ARCHIL_','This release','Only aws','Confirm an','Explicit model','Worker timeout','Archil worker','Handoff digest')) else type(e).__name__),file=sys.stderr);return 1

if __name__=='__main__': raise SystemExit(main())
