import os,re,smtplib,ssl
from email.message import EmailMessage
from fastapi import HTTPException

def validate(address,who):
    address=address.strip().lower()
    if len(address)>150 or not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}",address):
        raise HTTPException(422,'Please enter a valid email address.')
    if not who['org'].startswith('demo:') and address!=who['email']:
        raise HTTPException(422,'Use the email registered to your account.')
    return address

def enabled(x):
    return bool(x.get('contact') and not x.get('demo') and os.getenv('SMTP_HOST') and os.getenv('SMTP_FROM'))

def prepare(c,x):
    if not x.get('contact'):return
    ident=x['id'][:7]
    state=x['status']
    if state=='Investigating':
        title='Complaint registered'
        body='Your complaint has been registered. We are validating your purchase and reviewing the details.'
    elif state=='Needs review':
        title='Complaint under review'
        body='Your store is reviewing your complaint. We will update you when a decision is recorded.'
    else:
        title=state
        body=x['events'][-1]['detail']
    msg=dict(subject=f'{title} · Case #{ident}',body=f"Order {x['key']} · Case #{ident}\n\n{body}",status='Queued' if enabled(x) else 'Preview only')
    x.setdefault('mail',[]).append(msg)
    c.execute('insert into messages values(?,?,?,?,?,?)',(x['id'],len(x['mail']),x['contact'],msg['subject'],msg['body'],msg['status']))

def deliver(db,x):
    if not enabled(x):return
    idx=len(x['mail'])
    with db() as c:
        if c.execute("update messages set status='Sending' where cid=? and seq=? and status='Queued'",(x['id'],idx)).rowcount!=1:return
    try:
        msg=EmailMessage()
        msg['From']=os.environ['SMTP_FROM']
        msg['To']=x['contact']
        msg['Subject']=x['mail'][-1]['subject']
        msg.set_content(x['mail'][-1]['body'])
        with smtplib.SMTP(os.environ['SMTP_HOST'],int(os.getenv('SMTP_PORT','587')),timeout=7) as server:
            server.starttls(context=ssl.create_default_context())
            if os.getenv('SMTP_USER'):server.login(os.environ['SMTP_USER'],os.environ['SMTP_PASSWORD'])
            server.send_message(msg)
        status='Accepted by mail server'
    except Exception:
        status='Delivery failed'
    with db() as c:
        c.execute('update messages set status=? where cid=? and seq=?',(status,x['id'],idx))
