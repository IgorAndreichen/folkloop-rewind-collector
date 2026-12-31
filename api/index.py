"""Authenticated collector service; same protocol locally and on Vercel."""
import concurrent.futures, copy, hmac, json, os, queue, re, sys, threading, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import collector
from store import configured_store
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
STORE=None
STORE_LOCK=threading.Lock()

def store():
    global STORE
    with STORE_LOCK:
        if STORE is None:STORE=configured_store()
        return STORE

def authorized(request):
    secret=os.environ.get('REWIND_COLLECTOR_SECRET','')
    return len(secret)>=32 and hmac.compare_digest(request.headers.get('authorization',''),'Bearer '+secret)

def public_state(state):
    result={k:state[k] for k in ['done','error','warning','progress','cached'] if k in state}
    report=state.get('report')
    if report:
        fields=['profile','metrics','top','people','mentions','hours','words','interests','emoji','identity','conversationStyle','period','ready','creativeFeatures','highlightShowcase','complete','availability']
        if (report.get('repair') or {}).get('viewsUnavailable'):r_extra={'viewsUnavailable':True}
        else:r_extra={}
        r={k:report[k] for k in fields if k in report};r.update(r_extra)
        # Reinterpret saved reports without collecting or billing providers again.
        r['identity']=collector.report_analysis.portrait(report.get('metrics',{}),report.get('interests',[]),report.get('words',[]))
        r['conversationStyle']=collector.report_analysis.conversation_style(report.get('metrics',{}))
        r['peopleCoverage']={k:report.get('peopleCoverage',{}).get(k) for k in ['fromDate','toDate']}
        r['people']=[{k:p.get(k) for k in ['handle','displayName','avatar','name']} for p in report.get('people',[])]
        r['creativeCorpus']=[{k:p.get(k) for k in ['id','views','likes','replyCount','repostCount','quoteCount','bookmarkCount']} for p in report.get('creativeCorpus',[])]
        result['report']=r
    return result

def initialize_collector():
    collector.KEYS.update(x=os.environ.get('X_BEARER_TOKEN'),social=os.environ.get('SOCIALDATA_API_KEY'))
    collector.portrait_cache=lambda:{}
    def previous(handle):
        saved=store().lookup(handle.lower())
        return dict(report=saved['report']) if saved and saved.get('done') and saved.get('report') else None
    collector.cache_get=previous
    collector.cache_save=lambda handle,report:None
    collector.save_portraits=lambda report:None

@app.get('/health')
async def health():return {'ok':True}

@app.get('/report')
async def report_status(request:Request):
    if not authorized(request):return JSONResponse({'error':'Unauthorized'},status_code=401)
    handle=request.query_params.get('handle','').lower()
    if not re.fullmatch(r'[a-z0-9_]{1,15}',handle):return JSONResponse({'error':'Invalid username'},status_code=400)
    try:state=await __import__('asyncio').to_thread(store().lookup,handle)
    except Exception:return JSONResponse({'error':'Report storage is unavailable'},status_code=503)
    if state is None:return JSONResponse({'error':'Report not found'},status_code=404)
    return JSONResponse(public_state(state),headers={'Cache-Control':'no-store'})

REPAIRING=set()
REPAIR_LOCK=threading.Lock()

def repair_response(handle,saved):
    with REPAIR_LOCK:
        if handle in REPAIRING:
            state=public_state(saved);state['cached']=True;return JSONResponse(state)
        REPAIRING.add(handle)
    initialize_collector()
    report=copy.deepcopy(saved.get('report') or {})
    # Record the try before it starts, so a second visitor does not start another one.
    stamp=dict(saved);stamp['report']=copy.deepcopy(report)
    stamp['report']['repair']={**(report.get('repair') or {}),'at':__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()}
    try:store().update(handle,stamp)
    except Exception:pass
    updates=queue.Queue()
    def work():
        try:
            collector.repair_missing_views(report,handle,time.monotonic()+150)
            final=dict(saved);final['report']=report;final['done']=True
            if report.get('complete'):final.pop('warning',None)
            store().update(handle,final);updates.put(public_state(final))
        except Exception:
            updates.put(public_state(saved))
        finally:
            with REPAIR_LOCK:REPAIRING.discard(handle)
            updates.put(None)
    threading.Thread(target=work,daemon=True).start()
    def stream():
        yield json.dumps({'progress':'Completing missing view counts…'})+'\n'
        while True:
            try:item=updates.get(timeout=10)
            except queue.Empty:
                yield json.dumps({'progress':'Completing missing view counts…'})+'\n';continue
            if item is None:break
            yield json.dumps(item,separators=(',',':'))+'\n'
    return StreamingResponse(stream(),media_type='application/x-ndjson',headers={'Cache-Control':'no-store','X-Accel-Buffering':'no'})

@app.post('/report')
async def report(request:Request):
    if not authorized(request):return JSONResponse({'error':'Unauthorized'},status_code=401)
    if int(request.headers.get('content-length','0'))>1024:return JSONResponse({'error':'Request too large'},status_code=413)
    try:body=await request.json()
    except Exception:return JSONResponse({'error':'Invalid request'},status_code=400)
    handle=str(body.get('handle','')).lower();client=str(body.get('client',''))
    if not re.fullmatch(r'[a-z0-9_]{1,15}',handle) or not re.fullmatch(r'[a-f0-9]{64}',client):return JSONResponse({'error':'Invalid username'},status_code=400)
    if not os.environ.get('SOCIALDATA_API_KEY') or not os.environ.get('X_BEARER_TOKEN'):return JSONResponse({'error':'Report collection is not configured'},status_code=503)
    try:admission=await __import__('asyncio').to_thread(store().claim,handle,client)
    except Exception:return JSONResponse({'error':'Report storage is unavailable. No collection started.'},status_code=503)
    if not admission['admitted']:
        status=admission['status']
        if status in ['done','failed']:
            saved=admission.get('state',{})
            # A report saved without any view counters (the provider left them out) is completed from single-post lookups instead of staying "N/A" for good.
            if status=='done' and collector.needs_views_repair(saved.get('report')) and os.environ.get('SOCIALDATA_API_KEY'):
                return repair_response(handle,saved)
            state=public_state(saved);state['cached']=True
            return JSONResponse(state)
        if status=='running':return JSONResponse({'pending':True,'progress':'This report is already being collected. Try opening it shortly.'},status_code=202)
        return JSONResponse({'error':'Too many new reports. Please try again later.'},status_code=429)
    initialize_collector()
    job=dict(started=time.monotonic(),events=[],done=False)
    updates=queue.Queue()
    def snapshot(j):return {k:copy.deepcopy(v) for k,v in j.items() if k not in ['started','events','_on_publish']}
    def publish(j):
        state=snapshot(j);store().update(handle,state);updates.put(public_state(state))
    job['_on_publish']=publish
    def work():
        try:
            collector.live(handle,job)
            # Counters the search left out are completed before the report is saved (see needs_views_repair).
            if collector.needs_views_repair(job.get('report')):
                try:collector.repair_missing_views(job['report'],handle,job['started']+collector.DEADLINE_SECONDS+60)
                except Exception:pass
                if job['report'].get('complete'):job.pop('warning',None)
            final=snapshot(job)
            store().update(handle,final);updates.put(public_state(final))
        except Exception:
            failure={'error':'Collection could not finish. Saved results remain available.'}
            # Keep what was already saved: an error must not wipe the report.
            try:
                prior=store().lookup(handle) or {}
                failure={**prior,**failure}
            except Exception:pass
            try:store().update(handle,failure)
            except Exception:pass
            updates.put(failure)
        finally:updates.put(None)
    threading.Thread(target=work,daemon=True).start()
    def stream():
        while True:
            try:item=updates.get(timeout=10)
            except queue.Empty:
                yield json.dumps({'progress':'Collecting your next chapters…'})+'\n';continue
            if item is None:break
            yield json.dumps(item,separators=(',',':'))+'\n'
    return StreamingResponse(stream(),media_type='application/x-ndjson',headers={'Cache-Control':'no-store','X-Accel-Buffering':'no'})

