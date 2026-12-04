import os, sqlite3, secrets, hashlib, hmac, time, json, re, asyncio
from pathlib import Path
from contextlib import contextmanager
from fastapi import FastAPI, Request, Response, HTTPException, WebSocket, WebSocketDisconnect, UploadFile, File, Depends
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
ROOT=Path(__file__).parent
DATA=Path(os.getenv('DATA_DIR',ROOT/'data')); DATA.mkdir(parents=True,exist_ok=True)
MEDIA=DATA/'media'; MEDIA.mkdir(exist_ok=True)
INVITE=os.getenv('INVITE_CODE',''); SECURE=os.getenv('SECURE_COOKIE','0')=='1'
app=FastAPI(title='HajiaChat'); app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
@contextmanager
def db():
 c=sqlite3.connect(DATA/'chat.db',timeout=15); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON')
 try:
  yield c; c.commit()
 finally: c.close()
with db() as c:
 c.executescript('''PRAGMA journal_mode=WAL;
 CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, name TEXT NOT NULL, password TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, uid INTEGER REFERENCES users(id), expires INTEGER);
 CREATE TABLE IF NOT EXISTS contacts(a INTEGER REFERENCES users(id), b INTEGER REFERENCES users(id), state TEXT, PRIMARY KEY(a,b));
 CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, sender INTEGER REFERENCES users(id), recipient INTEGER REFERENCES users(id), kind TEXT, body TEXT, created INTEGER, media_id TEXT);
 CREATE TABLE IF NOT EXISTS media(id TEXT PRIMARY KEY, owner INTEGER REFERENCES users(id), mime TEXT, filename TEXT, size INTEGER);
 CREATE INDEX IF NOT EXISTS message_pair ON messages(sender,recipient,id);
 ''')
with db() as c:
 cols={r['name'] for r in c.execute('PRAGMA table_info(users)')}
 if 'avatar_id' not in cols:c.execute('ALTER TABLE users ADD COLUMN avatar_id TEXT')
 if 'about' not in cols:c.execute("ALTER TABLE users ADD COLUMN about TEXT NOT NULL DEFAULT ''")
 c.execute('CREATE TABLE IF NOT EXISTS statuses(id INTEGER PRIMARY KEY, owner INTEGER REFERENCES users(id), body TEXT, media_id TEXT, created INTEGER)')
def fail(code,msg): raise HTTPException(code,msg)
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def password(p,s=None):
 s=s or secrets.token_hex(16); return s+':'+hashlib.scrypt(p.encode(),salt=bytes.fromhex(s),n=16384,r=8,p=1).hex()
def user_for(token):
 if not token:return None
 with db() as c:
  r=c.execute('SELECT users.id,username,name,avatar_id,about FROM sessions JOIN users ON users.id=sessions.uid WHERE token=? AND expires>?',(digest(token),int(time.time()))).fetchone()
  return dict(r) if r else None
def auth(req:Request):
 u=user_for(req.cookies.get('hajia_session')); return u or fail(401,'Please sign in')
def same_origin(req:Request):
 origin=req.headers.get('origin'); host=req.headers.get('host'); allowed=os.getenv('APP_ORIGIN','').rstrip('/')
 if origin and origin not in ([allowed] if allowed else ['http://'+str(host),'https://'+str(host)]): fail(403,'Invalid origin')
@app.middleware('http')
async def security(req,call_next):
 if req.method in ('POST','PUT','DELETE','PATCH'):
  try: same_origin(req)
  except HTTPException as e:
   from fastapi.responses import JSONResponse
   return JSONResponse({'detail':e.detail},status_code=e.status_code)
 r=await call_next(req); r.headers['X-Content-Type-Options']='nosniff'; r.headers['Referrer-Policy']='same-origin'; r.headers['X-Frame-Options']='DENY'; r.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self' ws: wss:; object-src 'none'; frame-ancestors 'none'; base-uri 'self'"; return r
class Login(BaseModel):
 username:str; password:str; name:str=''; invite:str=''
limits={}
def throttle(key,maximum=12,window=60):
 now=time.monotonic(); a=[t for t in limits.get(key,[]) if now-t<window]
 if len(a)>=maximum: fail(429,'Too many attempts')
 limits[key]=a+[now]
def session(res,uid):
 t=secrets.token_urlsafe(32)
 with db() as c: c.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(t),uid,int(time.time())+604800))
 res.set_cookie('hajia_session',t,httponly=True,secure=SECURE,samesite='strict',max_age=604800)
@app.get('/')
def index():return FileResponse(ROOT/'static/index.html')
@app.post('/api/register')
def register(x:Login,req:Request,res:Response):
 throttle(('register',req.client.host)); u=x.username.lower().strip(); n=x.name.strip()
 if not INVITE or not hmac.compare_digest(x.invite,INVITE):fail(403,'Valid family invitation code required')
 if not re.fullmatch(r'[a-z0-9_]{3,30}',u) or not 1<=len(n)<=60 or not 10<=len(x.password)<=128:fail(400,'Use a 3–30 character username, a name and a 10+ character password')
 try:
  with db() as c: uid=c.execute('INSERT INTO users(username,name,password) VALUES(?,?,?)',(u,n,password(x.password))).lastrowid
 except sqlite3.IntegrityError:fail(409,'Username already exists')
 session(res,uid);return {'id':uid,'username':u,'name':n}
@app.post('/api/login')
def login(x:Login,req:Request,res:Response):
 throttle(('login',req.client.host));
 if len(x.password)>128:fail(401,'Invalid login')
 with db() as c:r=c.execute('SELECT * FROM users WHERE username=?',(x.username.lower().strip(),)).fetchone()
 if not r or not hmac.compare_digest(password(x.password,r['password'].split(':')[0]),r['password']):fail(401,'Invalid login')
 session(res,r['id']);return {k:r[k] for k in ('id','username','name')}
@app.post('/api/logout')
def logout(req:Request,res:Response):
 with db() as c:c.execute('DELETE FROM sessions WHERE token=?',(digest(req.cookies.get('hajia_session','')),))
 res.delete_cookie('hajia_session');return {'ok':True}
@app.get('/api/me')
def me(u=Depends(auth)):return u
@app.get('/api/ice')
def ice(u=Depends(auth)):
 servers=[{'urls':os.getenv('STUN_URL','stun:stun.l.google.com:19302')}]
 if os.getenv('TURN_URL') and os.getenv('TURN_SECRET'):
  import base64
  username=f'{int(time.time())+3600}:{u["id"]}'; credential=base64.b64encode(hmac.new(os.environ['TURN_SECRET'].encode(),username.encode(),hashlib.sha1).digest()).decode();servers.append({'urls':os.environ['TURN_URL'].split(','),'username':username,'credential':credential})
 return servers
connections={}
async def emit(uid,event):
 for ws in list(connections.get(uid,set())):
  try:await ws.send_json(event)
  except Exception:pass

def friends(a,b):
 with db() as c:return bool(c.execute("SELECT 1 FROM contacts WHERE state='accepted' AND ((a=? AND b=?) OR (a=? AND b=?))",(a,b,b,a)).fetchone())
@app.get('/api/contacts')
def contacts(u=Depends(auth)):
 with db() as c: rows=c.execute('''SELECT users.id,username,name,CASE WHEN state='accepted' THEN avatar_id END avatar_id,CASE WHEN state='accepted' THEN about END about,state, CASE WHEN contacts.a=? THEN 'outgoing' ELSE 'incoming' END direction FROM contacts JOIN users ON users.id=CASE WHEN contacts.a=? THEN contacts.b ELSE contacts.a END WHERE contacts.a=? OR contacts.b=? ORDER BY name''',(u['id'],)*4).fetchall()
 return [dict(r,online=bool(connections.get(r['id']))) for r in rows]
class Contact(BaseModel):username:str
@app.post('/api/contacts')
async def add(x:Contact,u=Depends(auth)):
 throttle(('contact',u['id']),20); a=u['id']
 with db() as c:
  b=c.execute('SELECT id FROM users WHERE username=?',(x.username.lower().strip(),)).fetchone()
  if not b or b['id']==a:fail(404,'Contact not found')
  b=b['id']; r=c.execute('SELECT * FROM contacts WHERE (a=? AND b=?) OR (a=? AND b=?)',(a,b,b,a)).fetchone()
  if r:fail(409,'Contact already exists or request is pending')
  c.execute("INSERT INTO contacts VALUES(?,?,'pending')",(a,b))
 await emit(b,{'type':'contacts'});return {'ok':True}
@app.post('/api/contacts/{peer}/accept')
async def accept(peer:int,u=Depends(auth)):
 with db() as c:
  if not c.execute("UPDATE contacts SET state='accepted' WHERE a=? AND b=? AND state='pending'",(peer,u['id'])).rowcount:fail(404,'Request not found')
 await emit(peer,{'type':'contacts'});return {'ok':True}
@app.delete('/api/contacts/{peer}')
async def remove(peer:int,u=Depends(auth)):
 a=u['id']
 with db() as c:c.execute('DELETE FROM contacts WHERE (a=? AND b=?) OR (a=? AND b=?)',(a,peer,peer,a))
 await emit(peer,{'type':'contacts'});return {'ok':True}
@app.get('/api/messages/{peer}')
def history(peer:int,before:int=2**62,u=Depends(auth)):
 if not friends(u['id'],peer):fail(403,'Not connected')
 with db() as c:rows=c.execute('SELECT * FROM messages WHERE ((sender=? AND recipient=?) OR (sender=? AND recipient=?)) AND id<? ORDER BY id DESC LIMIT 100',(u['id'],peer,peer,u['id'],before)).fetchall()
 return [dict(r) for r in reversed(rows)]
ALLOWED={'image/jpeg':'image','image/png':'image','image/webp':'image','image/gif':'image','video/mp4':'video','video/webm':'video','audio/webm':'audio','audio/ogg':'audio','audio/mp4':'audio','audio/mpeg':'audio','audio/wav':'audio','video/quicktime':'video'}
@app.post('/api/upload')
async def upload(file:UploadFile=File(...),u=Depends(auth)):
 throttle(('upload',u['id']),30); mime=(file.content_type or '').split(';')[0]
 if mime not in ALLOWED:fail(415,'Unsupported media type')
 mid=secrets.token_hex(24); p=MEDIA/mid; size=0
 try:
  with p.open('wb') as f:
   while chunk:=await file.read(65536):
    size+=len(chunk)
    if size>30*1024*1024:fail(413,'Maximum file size is 30 MB')
    f.write(chunk)
  if not size:fail(400,'Empty file')
  with db() as c:c.execute('INSERT INTO media VALUES(?,?,?,?,?)',(mid,u['id'],mime,(file.filename or 'media')[:150],size))
 except BaseException:p.unlink(missing_ok=True);raise
 return {'id':mid,'kind':ALLOWED[mime]}
@app.get('/api/media/{mid}')
def media(mid:str,u=Depends(auth)):
 with db() as c:
  r=c.execute('SELECT * FROM media WHERE id=?',(mid,)).fetchone()
  if not r:fail(404,'Media not found')
  if r['owner']!=u['id']:
   shared=c.execute('SELECT 1 FROM messages WHERE media_id=? AND recipient=?',(mid,u['id'])).fetchone()
   profile=c.execute('SELECT 1 FROM users WHERE id=? AND avatar_id=?',(r['owner'],mid)).fetchone()
   status=c.execute('SELECT 1 FROM statuses WHERE owner=? AND media_id=? AND created>?',(r['owner'],mid,int(time.time())-86400)).fetchone()
   if not shared and not ((profile or status) and friends(u['id'],r['owner'])):fail(403,'Access denied')
 return FileResponse(MEDIA/mid,media_type=r['mime'],headers={'Cache-Control':'private, no-store'})
class Message(BaseModel):kind:str='text';body:str='';media_id:str|None=None
@app.post('/api/messages/{peer}')
async def send(peer:int,x:Message,u=Depends(auth)):
 a=u['id'];throttle(('message',a),90)
 if not friends(a,peer):fail(403,'Not connected')
 if len(x.body)>4000:fail(400,'Message too long')
 with db() as c:
  if x.kind=='text':
   if not x.body.strip() or x.media_id:fail(400,'Invalid text')
  else:
   m=c.execute('SELECT * FROM media WHERE id=? AND owner=?',(x.media_id,a)).fetchone()
   if not m or ALLOWED[m['mime']]!=x.kind:fail(400,'Invalid media')
  mid=c.execute('INSERT INTO messages(sender,recipient,kind,body,created,media_id) VALUES(?,?,?,?,?,?)',(a,peer,x.kind,x.body,int(time.time()),x.media_id)).lastrowid
  msg=dict(c.execute('SELECT * FROM messages WHERE id=?',(mid,)).fetchone())
 await emit(peer,{'type':'message','message':msg});await emit(a,{'type':'message','message':msg});return msg
@app.websocket('/ws')
async def socket(ws:WebSocket):
 origin=ws.headers.get('origin');host=ws.headers.get('host');allowed=os.getenv('APP_ORIGIN','').rstrip('/')
 if origin not in ([allowed] if allowed else ['http://'+str(host),'https://'+str(host)]):await ws.close(code=1008);return
 token=ws.cookies.get('hajia_session');u=user_for(token)
 if not u:await ws.close(code=1008);return
 uid=u['id'];await ws.accept();connections.setdefault(uid,set()).add(ws)
 try:
  while True:
   raw=await ws.receive_text()
   if len(raw)>100000:await ws.close(code=1009);break
   if not user_for(token):await ws.close(code=1008);break
   try:e=json.loads(raw);peer=int(e.get('to',0));typ=e.get('type')
   except (ValueError,TypeError,AttributeError):continue
   if typ not in ('offer','answer','ice','hangup','reject','typing') or not friends(uid,peer):continue
   if typ=='offer' and not connections.get(peer):await ws.send_json({'type':'unavailable','from':peer,'callId':e.get('callId')});continue
   await emit(peer,{'type':typ,'from':uid,'name':u['name'],'callId':e.get('callId'),'data':e.get('data'),'video':bool(e.get('video'))})
 except WebSocketDisconnect:pass
 finally:
  connections[uid].discard(ws)
  if not connections[uid]:connections.pop(uid,None)
@app.get('/sw.js')
def worker():return FileResponse(ROOT/'static/sw.js',media_type='application/javascript',headers={'Service-Worker-Allowed':'/'})

class Profile(BaseModel):
 name:str; about:str=''; avatar_id:str|None=None
class Status(BaseModel):
 body:str=''; media_id:str|None=None
async def notify_friends(uid,typ):
 with db() as c: peers=c.execute("SELECT CASE WHEN a=? THEN b ELSE a END peer FROM contacts WHERE state='accepted' AND (a=? OR b=?)",(uid,uid,uid)).fetchall()
 for p in peers:await emit(p['peer'],{'type':typ})
@app.put('/api/profile')
async def profile(x:Profile,u=Depends(auth)):
 throttle(('profile',u['id']),20)
 if not 1<=len(x.name.strip())<=60 or len(x.about)>160:fail(400,'Invalid profile')
 with db() as c:
  if x.avatar_id:
   m=c.execute('SELECT * FROM media WHERE id=? AND owner=?',(x.avatar_id,u['id'])).fetchone()
   if not m or ALLOWED.get(m['mime'])!='image' or m['size']>5*1024*1024:fail(400,'Choose an image up to 5 MB')
  c.execute('UPDATE users SET name=?,about=?,avatar_id=? WHERE id=?',(x.name.strip(),x.about.strip(),x.avatar_id,u['id']))
 await notify_friends(u['id'],'contacts')
 return dict(u,name=x.name.strip(),about=x.about.strip(),avatar_id=x.avatar_id)
@app.get('/api/statuses')
def statuses(u=Depends(auth)):
 with db() as c:
  rows=c.execute("""SELECT statuses.*, users.name,users.avatar_id,media.mime FROM statuses JOIN users ON users.id=statuses.owner LEFT JOIN media ON media.id=statuses.media_id WHERE created>? AND (statuses.owner=? OR EXISTS(SELECT 1 FROM contacts WHERE state='accepted' AND ((a=? AND b=statuses.owner) OR (b=? AND a=statuses.owner)))) ORDER BY statuses.created DESC,statuses.id DESC""",(int(time.time())-86400,u['id'],u['id'],u['id'])).fetchall()
 return [dict(r) for r in rows]
@app.post('/api/statuses')
async def post_status(x:Status,u=Depends(auth)):
 throttle(('status',u['id']),15)
 if len(x.body)>1000 or not (x.body.strip() or x.media_id):fail(400,'Enter a status or choose media')
 with db() as c:
  if x.media_id:
   m=c.execute('SELECT * FROM media WHERE id=? AND owner=?',(x.media_id,u['id'])).fetchone()
   if not m or ALLOWED.get(m['mime']) not in ('image','video'):fail(400,'Invalid status media')
  c.execute('INSERT INTO statuses(owner,body,media_id,created) VALUES(?,?,?,?)',(u['id'],x.body.strip(),x.media_id,int(time.time())))
 await notify_friends(u['id'],'statuses');return {'ok':True}
@app.delete('/api/statuses/{sid}')
async def delete_status(sid:int,u=Depends(auth)):
 with db() as c:
  if not c.execute('DELETE FROM statuses WHERE id=? AND owner=?',(sid,u['id'])).rowcount:fail(404,'Status not found')
 await notify_friends(u['id'],'statuses');return {'ok':True}
