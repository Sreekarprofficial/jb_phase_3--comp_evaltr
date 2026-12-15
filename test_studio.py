import os,tempfile,io,concurrent.futures,json
from datetime import date,timedelta
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas
from PIL import Image,ImageFont,ImageDraw
from app import app
from engine import orders
import pytest
@pytest.fixture
def client(tmp_path,monkeypatch):
    import sqlite3
    from app import db
    path=str(tmp_path/'test.sqlite')
    with db() as c:
        schema=c.execute("select sql from sqlite_master where type='table'").fetchall()
    monkeypatch.setenv('DB',path)
    with db() as c:
        for sql, in schema:c.execute(sql)
    c=TestClient(app,headers={'X-Studio':'1'})
    c.post('/auth/demo-admin')
    return c
def submit(client,k='DS-1042',invoice=None,**kw):
    o=orders()[k]
    d=dict(key=k,amount=o['amount'],purchased=o['date'],message='These arrived broken and damaged. Please refund.')
    d.update(kw)
    r=client.post('/run',data=d,files={'invoice':('proof',invoice)} if invoice else None)
    assert r.status_code==200,r.text
    events=[json.loads(s) for s in r.text.splitlines()]
    assert len(events[-1]['events']) in (7,8)
    assert len({step['agent'] for step in events[-1]['trace']})==5
    return events[-1]
def pdf(a):
    f=io.BytesIO()
    c=Canvas(f);c.drawString(100,650,f'Order DS-1042    Total INR {a}');c.save()
    return f.getvalue()
@pytest.mark.parametrize('a,expected',[(7999,7999),(1,0)])
def test_pdf(client,a,expected):
    x=submit(client,invoice=pdf(a))
    assert x['refund']==expected and 'DS-1042' in x['events'][2]['detail']
def test_png(client):
    img=Image.new('RGB',(1100,200),'white')
    ImageDraw.Draw(img).text((40,60),'Order DS-1042    Total INR 7999',font=ImageFont.truetype('DejaVuSans.ttf',46),fill='black')
    f=io.BytesIO();img.save(f,'PNG')
    assert submit(client,invoice=f.getvalue())['refund']==7999
@pytest.mark.parametrize('kwargs',[dict(invoice=b'invalid'),dict(purchased='2099-10-10'),dict(amount=7998),dict(message='Please replace damaged headphones'),dict(message='The wrong size was sent'),dict(message='Broken and unsafe'),dict(k='DS-1045')])
def test_review(client,kwargs):
    x=submit(client,**kwargs)
    assert x['status']=='Needs review' and x['refund']==0
@pytest.mark.parametrize('action',['Declined','Refund approved','Replacement','Store credit'])
def test_human(client,action):
    x=submit(client,'DS-1043')
    url='/review/'+x['id']
    args=dict(action=action,note='Confirmed with merchant.')
    other=TestClient(app,headers={'X-Studio':'1'});other.post('/auth/demo-admin')
    assert other.post(url,data=args).status_code==404
    r=client.post(url,data=args).json()
    assert r['refund']==(3499 if action=='Refund approved' else 0)
    assert action in r['events'][-1]['detail']
    assert client.post(url,data=args).status_code==409
def test_race(client):
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        rows=list(pool.map(lambda _:submit(client),range(2)))
    assert sum(x['refund'] for x in rows)<=7999
    for x in rows:
        if not x['refund']:
            client.post('/review/'+x['id'],data={'action':'Refund approved','note':'Confirmed by reviewer'})
    assert sum(x['refund'] for x in client.get('/workspace').json()['cases'])==7999
@pytest.mark.parametrize('days,amount',[(30,7999),(31,0),(-1,0)])
def test_boundary(client,monkeypatch,days,amount):
    data=orders();d=str(date.today()-timedelta(days=days))
    data['DS-1042']['date']=d
    monkeypatch.setattr('app.orders',lambda:data)
    assert submit(client,purchased=d)['refund']==amount

def test_delegation_and_return(client,monkeypatch):
    import agents
    monkeypatch.setattr(agents,'MODEL',agents.Path(__file__))
    def select(role,context,tools):
        if role==3 and 'Ask customer agent to clarify remedy' in tools:
            return tools.index('Ask customer agent to clarify remedy')
        return 0
    monkeypatch.setattr(agents,'rank',select)
    case=submit(client,message="Please replace these broken headphones.")
    steps=case['trace']
    assert [step['agent'] for step in steps[3:6]]==['Resolution Strategy','Customer Interaction','Resolution Strategy']
    assert steps[5]['source']=='Customer Interaction'
    assert case['status']=='Needs review'

def test_model_failure_is_visible(client,monkeypatch):
    import agents
    monkeypatch.setattr(agents,'MODEL',agents.Path(__file__))
    def fail(*args):
        raise RuntimeError('Offline')
    monkeypatch.setattr(agents,'rank',fail)
    x=submit(client,amount=1)
    assert x['model_error']=='RuntimeError' and x['refund']==0
    assert all(step['mode']=='Rules fallback' for step in x['trace'])

def test_live_llm_if_installed(client):
    from agents import MODEL
    if not MODEL.is_file():pytest.skip('No model installed')
    x=submit(client,k='DS-1043',message='My broken speaker needs a replacement.')
    assert all(step['mode']=='Qwen 2.5' and step['tool'] in step['options'] for step in x['trace'])
    assert any(step['source']=='Resolution Strategy' and step['agent']!='Email Notification' for step in x['trace'])

def test_customer_permissions(client):
    from app import db
    headers={'X-Studio':'1'}
    admin=TestClient(app,headers=headers)
    assert admin.post('/auth/register',data=dict(email='owner@shop.test',pw='TestOnly4!',company='Shop')).is_success
    for i,k in enumerate(['DS-1042','DS-1043']):
        assert admin.post('/customers',data=dict(keys=k,email=f'buyer{i}@shop.test',pw='TestOnly5!')).is_success
    buyer=TestClient(app,headers=headers)
    login=lambda i:buyer.post('/auth/login',data=dict(email=f'buyer{i}@shop.test',pw='TestOnly5!'))
    assert login(0).is_success
    assert buyer.get('/workspace').status_code==403
    assert buyer.get('/account').status_code==403
    assert buyer.post('/examples').status_code==403
    assert buyer.post('/my-complaints',data=dict(key='DS-1043',contact='buyer0@shop.test',message='Wrong item')).status_code==403
    assert buyer.get('/admin').url.path=='/complaints'
    assert buyer.get('/studio').url.path=='/complaints'
    assert buyer.post('/my-complaints',data=dict(key='DS-1042',contact='buyer0@shop.test',message='Replace these damaged headphones.')).status_code==202
    case=buyer.get('/my-complaints').json()['cases'][0]
    assert case['status']=='Under review' and not {'events','trace','order','reason'} & case.keys()
    url='/review/'+case['id']
    payload=dict(action='Replacement',note='We will replace your item.')
    assert buyer.post(url,data=payload).status_code==403
    assert client.post(url,data=payload).status_code==404
    assert admin.post(url,data=payload).is_success
    assert buyer.get('/my-complaints').json()['cases'][0]['reply']==payload['note']
    buyer.post('/auth/logout')
    assert buyer.get('/my-complaints').status_code==401
    assert login(1).is_success
    assert buyer.get('/my-complaints').json()['cases']==[]

@pytest.mark.parametrize('invoice',[None,b'not an invoice'])
def test_customer_can_submit_without_readable_invoice(client,invoice):
    buyer=TestClient(app,headers={'X-Studio':'1'})
    assert buyer.post('/auth/demo-customer').is_success
    files={'invoice':('invoice.txt',invoice,'text/plain')} if invoice else None
    response=buyer.post('/my-complaints',data=dict(
        key='DS-1042',contact='customer@example.test',
        message='These headphones arrived damaged.'
    ),files=files)
    assert response.status_code==202,response.text
    cases=buyer.get('/my-complaints').json()['cases']
    assert len(cases)==1
    if invoice:
        assert cases[0]['status']=='Under review'

def test_email_delivery_local_mock(client,monkeypatch):
    from unittest.mock import MagicMock
    import notifications
    from app import db
    monkeypatch.setenv('SMTP_HOST','example.test')
    monkeypatch.setenv('SMTP_FROM','store@example.test')
    fake=MagicMock()
    monkeypatch.setattr(notifications.smtplib,'SMTP',fake)
    x=dict(id='case1234',contact='buyer@example.test',key='DS-1042',status='Investigating')
    for state in ['Investigating','Needs review','Replacement']:
        x.update(status=state,events=[dict(detail='Replacement confirmed.')])
        with db() as c:notifications.prepare(c,x)
        notifications.deliver(db,x)
        notifications.deliver(db,x)
    smtp=fake.return_value.__enter__.return_value
    assert smtp.send_message.call_count==3 and smtp.starttls.call_count==3
    assert smtp.send_message.call_args.args[0]['To']==x['contact']
    with db() as c:assert c.execute("select count(*) from messages where status='Accepted by mail server'").fetchone()[0]==3
