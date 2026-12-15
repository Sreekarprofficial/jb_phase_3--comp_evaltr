import notifications
from engine import extract
import asyncio,sqlite3,json,secrets,os,time,uuid
from datetime import date,datetime,timezone
from fastapi import FastAPI,Request,HTTPException,Form,UploadFile
from fastapi.responses import FileResponse,StreamingResponse
from engine import orders
from agents import Team, MODEL
from contextlib import contextmanager
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
@contextmanager
def db():
    c=sqlite3.connect(os.getenv('DB','studio.sqlite'))
    try:
        with c:yield c
    finally:c.close()
with db() as c:
    c.execute('create table if not exists messages(cid text,seq integer,recipient text,subject text,body text,status text,primary key(cid,seq))')
    c.execute('create table if not exists cases(id text primary key,owner text,k text,body text)')
    c.execute('create table if not exists awards(owner text,k text, primary key(owner,k))')
    c.execute("create table if not exists purchases(org text,k text,email text,body text,primary key(org,k))")
def catalog(who):
    result={k:o for k,o in orders().items() if k in json.loads(who['keys'])}
    with db() as c:
        result.update({k:json.loads(v) for k,v in c.execute("select k,body from purchases where org=? and email=?",(who['org'],who['email']))})
    return result

@app.post('/import')
async def ingest(request:Request,file:UploadFile):
    import csv,io,re
    who=require(request)
    raw=await file.read(1000001)
    if len(raw)>1000000:raise HTTPException(422,'CSV exceeds 1 MB')
    n=0
    try:
        with db() as c:
            for row in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))):
                k=row['order_id'].strip().upper()
                email=row['email'].lower().strip()
                if email=='demo' and who['org'].startswith('demo:'):email='customer'+who['org'][5:]+'@demo.invalid'
                if not c.execute("select 1 from users where email=? and org=? and role='customer'",(email,who['org'])).fetchone():raise ValueError
                o=dict(name=row['name'].strip(),item=row['product'].strip(),amount=int(row['amount']),date=date.fromisoformat(row['date']).isoformat(),finding='Pending')
                if not re.fullmatch('[A-Z0-9-]{2,48}',k) or k in orders() or not o['name'] or not o['item'] or not 0<o['amount']<=10000000 or o['date']>str(date.today()):raise ValueError
                c.execute('insert into purchases values(?,?,?,?)',(who['org'],k,email,json.dumps(o)))
                n+=1
            if not n:raise ValueError
    except (ValueError,KeyError,AttributeError,sqlite3.IntegrityError,csv.Error):
        raise HTTPException(422,f'Check row {n+2}. Use a unique ID, an existing customer email, whole rupees and YYYY-MM-DD.')
    return {'count':n}
def now():return datetime.now(timezone.utc).isoformat(timespec='milliseconds')
from access import install
require=install(app,db,orders)
def owner(req):return require(req)['org']

def public_case(x):
    status={'Needs review':'Under review','Investigating':'Processing'}.get(x['status'],x['status'])
    return dict(id=x['id'],key=x['key'],message=x['message'],created=x['created'],status=status,
                refund=x['refund'],reply=x['reason'] if status not in ('Processing','Under review') else '')

@app.get('/my-complaints')
def mine(request:Request):
    who=require(request,'customer')
    allowed=json.loads(who['keys'])
    with db() as c:
        rows=c.execute('select body from cases where owner=? order by rowid desc',(who['org'],)).fetchall()
        messages=c.execute('select m.cid,m.subject,m.body,m.status from messages m join cases c on c.id=m.cid where c.owner=? order by m.seq',(who['org'],)).fetchall()
    visible={x['id']:public_case(x) for r, in rows if (x:=json.loads(r)).get('customer')==who['email']}
    for cid,title,body,state in messages:
        if cid in visible:visible[cid].setdefault('mail',[]).append(dict(subject=title,body=body,status=state))
    demo=who['org'].startswith('demo:')
    return dict(email='' if demo else who['email'],outgoing=notifications.enabled(dict(contact=True,demo=demo)),company=who['company'],orders={k:{f:o[f] for f in ('item','amount','date')} for k,o in catalog(who).items()},
                cases=list(visible.values()))

@app.post('/invoice-check')
async def check_invoice(request:Request,invoice:UploadFile):
    require(request,'customer')
    data=await invoice.read(3000001)
    if not data or len(data)>3000000:raise HTTPException(422,'Choose a nonempty invoice up to 3 MB.')
    result,invalid=await asyncio.to_thread(extract,data)
    if invalid:raise HTTPException(422,'Invoice not recognized. Choose a readable receipt with an order number and total, or remove the file.')
    return dict(order=result[0],amount=result[1])

@app.post('/my-complaints')
async def submit_complaint(request:Request,key:str=Form(),message:str=Form(min_length=5,max_length=1600),invoice:UploadFile|None=None,manual:str=Form(''),product:str=Form(''),paid:str=Form(''),when:str=Form(''),remedy:str=Form(''),contact:str=Form()):
    import re
    who=require(request,'customer')
    contact=notifications.validate(contact,who)
    custom=key in ('_missing','_store')
    if custom:
        try:
            k=manual.strip().upper()
            if not re.fullmatch('[A-Z0-9-]{2,48}',k) or not product.strip() or not 0<int(paid)<=10000000:raise ValueError
            purchased=date.fromisoformat(when)
            if purchased>date.today():raise ValueError
        except ValueError:raise HTTPException(422,'Check the order ID, product, date and whole rupee amount.')
        o=dict(name='Customer',item=product[:100],amount=int(paid),date=when,finding='Pending',manual=True)
        message=('Physical store' if key=='_store' else 'Unlisted order')+' · '+message
        key=k
    else:
        o=catalog(who).get(key)
        if not o:raise HTTPException(403,'Order unavailable.')
    if remedy:message+=' · Requested remedy: '+remedy[:40]
    return await investigate(who['org'],key,o['amount'],date.fromisoformat(o['date']),message,invoice,who['email'],o,contact)

@app.get('/workspace')
def workspace(request:Request):
    with db() as c:
        rows=c.execute('select body from cases where owner=? order by rowid desc',(owner(request),)).fetchall()
    return dict(model=MODEL.is_file(),orders=orders(),cases=[json.loads(x[0]) for x in rows])

def record(x,name,detail):
    x['events'].append(dict(agent=name,detail=detail,time=now()))
def draft(x,opening=""):
    record(x,'Communication',f"Hi {x['order']['name'].split()[0]}, thank you for contacting us about {x['key']}. {opening} {x['status']}. {x['reason']} "+(f"Refund approved for ₹{x['refund']:,}." if x['refund'] else "No cash refund has been issued.")+" Reply with any additional information.")
def award(c,u,k):
    return c.execute('insert or ignore into awards values(?,?)',(u,k)).rowcount==1
def save(c,x):
    c.execute('update cases set body=? where id=?',(json.dumps(x),x['id']))
def line(x):return json.dumps(x)+'\n'

@app.post('/run')
async def run(request:Request,key:str=Form(),amount:int=Form(gt=0,le=10000000),purchased:date=Form(),message:str=Form(min_length=5,max_length=1600),invoice:UploadFile|None=None):
    return await investigate(owner(request),key,amount,purchased,message,invoice)

async def investigate(u,key,amount,purchased,message,invoice,customer=None,provided=None,contact=None):
    o=provided or orders().get(key)
    if not o or len(message.strip())<5:raise HTTPException(422,'Select a known order and describe the issue.')
    data=await invoice.read(3000001) if invoice else b''
    if len(data)>3000000 or (invoice and not data):raise HTTPException(422,'Provide a nonempty file under 3 MB.')
    if data and customer:
        parsed,invalid=await asyncio.to_thread(extract,data)
        if invalid:
            raise HTTPException(422,'We could not read an invoice. Upload a clear invoice with an order number and total, or remove the file to continue without it.')
    x=dict(contact=contact,demo=u.startswith('demo:'),customer=customer,id=uuid.uuid4().hex,key=key,order=o,message=message,amount=amount,purchased=str(purchased),events=[],status='Investigating',refund=0,reason='',created=now())
    with db() as c:
        notifications.prepare(c,x)
        c.execute('insert into cases values(?,?,?,?)',(x['id'],u,key,json.dumps(x)))
    async def stream():
        start=time.monotonic()
        try:
            yield line(x)
            def history():
                with db() as c:
                    rows=c.execute('select body from cases where owner=? and k=? and id!=? order by rowid desc limit 5',(u,key,x['id'])).fetchall()
                return [json.loads(r[0])['status'] for r in rows]
            team=Team(x,history)
            flags=['Unverified purchase. Confirm the order and buyer before approval'] if o.get('manual') else []
            async for stage,detail in team.investigate(data,flags):
                record(x,stage,detail)
                yield line(x)
            opening=await team.compose(flags)
            with db() as c:
                if not flags and not award(c,u,key):flags.append('Order already compensated')
                x.update(status='Needs review' if flags else 'Refund approved',reason='. '.join(flags)+'.' if flags else 'The merchant confirmed damage within the return window.',refund=0 if flags else amount)
                record(x,'Resolution',x['status']+' · '+x['reason'])
                draft(x,opening if not "Order already compensated" in flags else "")
                x['ms']=round((time.monotonic()-start)*1000,1)
                notifications.prepare(c,x)
                save(c,x)
            yield line(x)
        finally:
            if x['status']=='Investigating':
                x.update(status='Needs review',reason='Investigation interrupted. Check the evidence manually.')
                record(x,'Resolution',x['reason'])
                with db() as c:save(c,x)
    if customer:
        from fastapi import BackgroundTasks
        async def process():
            await asyncio.to_thread(notifications.deliver,db,x)
            async for _ in stream():pass
            await asyncio.to_thread(notifications.deliver,db,x)
        tasks=BackgroundTasks()
        tasks.add_task(process)
        from fastapi.responses import JSONResponse
        return JSONResponse(public_case(x),status_code=202,background=tasks)
    return StreamingResponse(stream(),media_type='application/x-ndjson',headers={'X-Accel-Buffering':'no','Cache-Control':'no-store'})

def demo_owner(request):
    import hashlib
    return 'sample:'+hashlib.sha256(owner(request).encode()).hexdigest()

@app.post('/examples')
def examples(request:Request):
    from pathlib import Path
    u=demo_owner(request)
    with db() as c:
        c.execute('begin immediate')
        if not c.execute('select 1 from cases where owner=?',(u,)).fetchone():
            for i,run in enumerate(json.loads(Path('demo-traces.json').read_text())):
                key=run['order']
                events=run['events']
                if i==2:
                    events=events[:next(j for j,e in enumerate(events) if e['agent']=='Human review')]
                result=next(e for e in reversed(events) if e['agent'] in ('Resolution','Human review'))
                status,reason=result['detail'].split(' · ',1)
                order=orders()[key]
                order['date']=next(e['detail'].split(' · ')[2] for e in events if e['agent']=='Evidence')
                refund=order['amount'] if status=='Refund approved' else 0
                if refund:award(c,u,key)
                x=dict(id=uuid.uuid4().hex,key=key,order=order,message=run['complaint'],amount=order['amount'],
                       purchased=order['date'],events=events,status=status,refund=refund,reason=reason,
                       created=events[0]['time'],trace=run['actions'],sample=True)
                c.execute('insert into cases values(?,?,?,?)',(x['id'],u,key,json.dumps(x)))
        return [json.loads(r[0]) for r in c.execute('select body from cases where owner=? order by rowid desc',(u,))]

@app.post('/review/{cid}')
def review(cid:str,request:Request,action:str=Form(),note:str=Form(max_length=300),sample:bool=False):
    u=demo_owner(request) if sample else owner(request)
    if len(note.strip())<5 or action not in ['Refund approved','Replacement','Store credit','Declined']:raise HTTPException(422,'Provide a decision and a clear customer-facing reason.')
    with db() as c:
        c.execute('begin immediate')
        row=c.execute('select body from cases where owner=? and id=?',(u,cid)).fetchone()
        if not row:raise HTTPException(404,'Case unavailable')
        x=json.loads(row[0])
        if x['status']!='Needs review':raise HTTPException(409,'Already decided')
        if action!='Declined':
            if x['order'].get('manual'):
                found=c.execute('select body from purchases where org=? and k=? and email=?',(u,x['key'],x['customer'])).fetchone()
                if not found or any(str(json.loads(found[0])[f]).casefold()!=str(x['order'][f]).casefold() for f in ('amount','item','date')):
                    raise HTTPException(409,'Import a matching merchant order for this customer before approval.')
            if x['amount']!=x['order']['amount']:raise HTTPException(409,'Amount mismatch. Decline and resubmit corrected details.')
            if not award(c,u,x['key']):raise HTTPException(409,'A remedy already exists for this order.')
        x.update(status=action,reason=note,refund=x['order']['amount'] if action=='Refund approved' else 0)
        record(x,'Human review',action+' · '+note)
        draft(x)
        notifications.prepare(c,x)
        save(c,x)
    notifications.deliver(db,x)
    return x

@app.get('/watch')
def watch():return FileResponse('watch.html')

@app.get('/watch/frame')
def frame():return FileResponse('watch.jpg')

@app.get('/watch/replay')
def replay():return FileResponse('watch.mp4',media_type='video/mp4')

@app.get('/watch/status')
def status():
    from pathlib import Path
    return {'done':Path('watch.mp4').exists(),'step':Path('watch.txt').read_text() if Path('watch.txt').exists() else 'Getting ready'}
