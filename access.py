import hashlib, secrets, time, os, re, sqlite3,json
from fastapi import HTTPException,Request,Form
from fastapi.responses import FileResponse,RedirectResponse,JSONResponse

def digest(value):return hashlib.sha256(value.encode()).hexdigest()
def password(value,salt):
    return hashlib.scrypt(value.encode(),salt=salt.encode(),n=16384,r=8,p=1).hex()

def install(app,db,orders):
    with db() as c:
        c.execute('create table if not exists users(email text primary key, salt text, secret text, role text, org text, company text, keys text)')
        c.execute('create table if not exists sessions(id text primary key,email text,expires integer)')
    def cookie(role):return 'sid_customer' if role=='customer' else 'sid'
    def user(req,role):
        with db() as c:
            c.row_factory=sqlite3.Row
            row=c.execute('select u.email,role,org,company,keys from users u join sessions s on s.email=u.email where s.id=? and expires>? and role=?',(digest(req.cookies.get(cookie(role),'')),time.time(),role)).fetchone()
        return dict(row) if row else None
    def require(req,role='admin'):
        who=user(req,role)
        if not who:
            if user(req,'customer' if role=='admin' else 'admin'):raise HTTPException(403,'Access restricted.')
            raise HTTPException(401,'Please sign in again.')
        if req.headers.get('x-studio')!='1' or who['role']!=role:raise HTTPException(403,'Access restricted.')
        return who
    def create(c,email,pw,company,org,keys=None):
        salt=secrets.token_hex(16)
        if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email) or len(email)>150 or not 8<=len(pw)<=128 or not company.strip():
            raise HTTPException(422,'Use a valid email, business name and password of 8–128 characters.')
        try:c.execute('insert into users values(?,?,?,?,?,?,?)',(email,salt,password(pw,salt),'admin' if keys is None else 'customer',org,company,json.dumps(keys or [])))
        except sqlite3.IntegrityError:raise HTTPException(409,'This email is already registered.')
    def session(req,c,email,role):
        token=secrets.token_urlsafe(32)
        c.execute('delete from sessions where id=? or expires<=?',(digest(req.cookies.get(cookie(role),'')),time.time()))
        c.execute('insert into sessions values(?,?,?)',(digest(token),email,time.time()+43200))
        r=JSONResponse(dict(path='/admin?mine=1' if role=='admin' else '/complaints'))
        r.set_cookie(cookie(role),token,httponly=True,samesite='lax',secure=req.url.scheme=='https',max_age=43200)
        return r
    @app.middleware('http')
    async def guard(req,call_next):
        if req.method=='POST' and req.headers.get('x-studio')!='1':return JSONResponse({'detail':'Use the application.'},403)
        res=await call_next(req)
        res.headers['Cache-Control']='no-store'
        return res
    @app.get('/')
    @app.get('/login')
    @app.get('/customer-login')
    @app.get('/admin')
    @app.get('/studio')
    @app.get('/complaints')
    def page(request:Request):
        path=request.url.path
        if path=='/customer-login':return FileResponse('customer-login.html')
        if path=='/login':return FileResponse('login.html')
        if path=='/complaints':
            return FileResponse('complaints.html') if user(request,'customer') else RedirectResponse('/customer-login')
        if path=='/':return FileResponse('login.html')
        if user(request,'admin'):return FileResponse('index.html' if path=='/studio' else 'admin.html')
        return RedirectResponse('/complaints' if user(request,'customer') else '/login')
    @app.post('/auth/{action}')
    def auth(action:str,request:Request,email:str=Form(''),pw:str=Form(''),company:str=Form('',max_length=80)):
        email=email.strip().lower()
        with db() as c:
            if action in ('logout','logout-customer','logout-admin'):
                r=JSONResponse({'path':'/login'})
                for role in ('customer','admin'):
                    if action in ('logout','logout-'+role):
                        c.execute('delete from sessions where id=?',(digest(request.cookies.get(cookie(role),'')),))
                        r.delete_cookie(cookie(role))
                return r
            if action=='register':
                create(c,email,pw,company.strip(),secrets.token_hex(20))
                return session(request,c,email,'admin')
            if action in ('login','login-customer'):
                row=c.execute('select salt,secret,role from users where email=?',(email,)).fetchone()
                if not row or (action=="login-customer" and row[2]!="customer") or len(pw)>128 or not secrets.compare_digest(password(pw,row[0]),row[1]):raise HTTPException(401,'Email or password is incorrect.')
                return session(request,c,email,row[2])
            if action in ('demo-admin','demo-customer'):
                key=request.cookies.get('demo') or secrets.token_hex(32)
                org='demo:'+digest(key)
                role=action[5:]
                c.execute('begin immediate')
                for label,keys in [('admin',None),('customer',['DS-1042','DS-1043'])]:
                    addr=label+org[5:]+'@demo.invalid'
                    if not c.execute('select 1 from users where email=?',(addr,)).fetchone():
                        create(c,addr,secrets.token_hex(24),'Nova Electronics',org,keys)
                r=session(request,c,role+org[5:]+'@demo.invalid',role)
                r.set_cookie('demo',key,httponly=True,samesite='lax',max_age=604800)
                return r
            raise HTTPException(404)
    @app.post('/customers')
    def customer(request:Request,email:str=Form(),pw:str=Form(),keys:list[str]=Form()):
        who=require(request)
        if who['org'].startswith('demo:'):raise HTTPException(403,'Register a business to create customer accounts.')
        if not keys or not set(keys)<=orders().keys():raise HTTPException(422,'Choose an order.')
        with db() as c:
            c.execute('begin immediate')
            for row, in c.execute('select keys from users where org=?',(who['org'],)):
                if set(keys)&set(json.loads(row)):raise HTTPException(409,'An order is already assigned.')
            create(c,email.strip().lower(),pw,who['company'],who['org'],keys)
        return {'ok':True}
    @app.get('/account')
    def account(request:Request):
        who=require(request)
        with db() as c:
            assigned=[k for row, in c.execute('select keys from users where org=?',(who['org'],)) for k in json.loads(row)]
        return dict(company=who['company'],demo=who['org'].startswith('demo:'),available={k:o['item'] for k,o in orders().items() if k not in assigned})
    return require
