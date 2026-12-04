import os,tempfile,unittest
from fastapi.testclient import TestClient
TEMP=tempfile.TemporaryDirectory();os.environ['DATA_DIR']=TEMP.name;os.environ['INVITE_CODE']='test-family-code';os.environ['SECURE_COOKIE']='0';os.environ['APP_ORIGIN']='http://testserver'
from main import app
class ChatTest(unittest.TestCase):
 def test_flow(self):
  a,b,c=[TestClient(app) for _ in range(3)]
  for client,name in zip((a,b,c),('alice','bob','charlie')):
   r=client.post('/api/register',json={'username':name,'password':'long-password123','name':name.title(),'invite':'test-family-code'});self.assertEqual(r.status_code,200)
  aid=a.get('/api/me').json()['id'];bid=b.get('/api/me').json()['id'];self.assertEqual(a.post(f'/api/messages/{bid}',json={'body':'no'}).status_code,403)
  self.assertEqual(a.post('/api/contacts',json={'username':'bob'}).status_code,200);self.assertEqual(b.post(f'/api/contacts/{aid}/accept').status_code,200)
  r=a.post(f'/api/messages/{bid}',json={'body':'Hello family'});self.assertEqual(r.status_code,200)
  r=a.post('/api/upload',files={'file':('voice.webm',b'test bytes','audio/webm')});self.assertEqual(r.status_code,200);mid=r.json()['id'];self.assertEqual(b.get('/api/media/'+mid).status_code,403)
  self.assertEqual(a.post(f'/api/messages/{bid}',json={'kind':'audio','media_id':mid}).status_code,200);self.assertEqual(b.get('/api/media/'+mid).content,b'test bytes');self.assertEqual(c.get('/api/media/'+mid).status_code,403);self.assertEqual(c.get(f'/api/messages/{bid}').status_code,403)
  pic=a.post('/api/upload',files={'file':('photo.png',b'test image','image/png')}).json()['id']
  self.assertEqual(a.put('/api/profile',json={'name':'Alice new','about':'Family','avatar_id':pic}).status_code,200)
  self.assertEqual(b.get('/api/media/'+pic).status_code,200);self.assertEqual(c.get('/api/media/'+pic).status_code,403)
  self.assertEqual(b.get('/api/contacts').json()[0]['avatar_id'],pic)
  photo=a.post('/api/upload',files={'file':('status.png',b'test status','image/png')}).json()['id']
  self.assertEqual(a.post('/api/statuses',json={'body':'Hello','media_id':photo}).status_code,200)
  statuses=b.get('/api/statuses').json();self.assertEqual(len(statuses),1);self.assertEqual(c.get('/api/statuses').json(),[])
  self.assertEqual(b.get('/api/media/'+photo).status_code,200);self.assertEqual(c.get('/api/media/'+photo).status_code,403)
  self.assertEqual(b.delete('/api/statuses/'+str(statuses[0]['id'])).status_code,404)
  self.assertEqual(a.delete('/api/statuses/'+str(statuses[0]['id'])).status_code,200);self.assertEqual(b.get('/api/media/'+photo).status_code,403)
  self.assertEqual(len(b.get(f'/api/messages/{aid}').json()),2);a.post('/api/logout');self.assertEqual(a.get('/api/me').status_code,401);self.assertEqual(a.post('/api/login',json={'username':'alice','password':'long-password123'}).status_code,200)
  self.assertEqual(a.post('/api/contacts',headers={'origin':'https://evil.example'},json={'username':'charlie'}).status_code,403)

class GroupExpiryTest(unittest.TestCase):
 def test_group_and_expiry(self):
  from main import db,MEDIA,cleanup_images
  import time
  a,b,c,d=[TestClient(app) for _ in range(4)]
  for client,name in zip((a,b,c,d),('groupalice','groupbob','groupcarol','outsider')):
   self.assertEqual(client.post('/api/register',json={'username':name,'password':'long-password123','name':name,'invite':'test-family-code'}).status_code,200)
  aid,bid,cid,did=[x.get('/api/me').json()['id'] for x in (a,b,c,d)]
  for client,name in [(b,'groupbob'),(c,'groupcarol')]:
   self.assertEqual(a.post('/api/contacts',json={'username':name}).status_code,200)
   self.assertEqual(client.post(f'/api/contacts/{aid}/accept').status_code,200)
  self.assertEqual(a.post('/api/groups',json={'name':'Bad','members':[did]}).status_code,400)
  r=a.post('/api/groups',json={'name':'Family','members':[bid,cid]});self.assertEqual(r.status_code,200);gid=r.json()['id'];path=f'/api/groups/{gid}/messages'
  self.assertEqual(d.get(path).status_code,403);self.assertEqual(d.post(path,json={'body':'no'}).status_code,403)
  self.assertEqual(a.post(path,json={'body':'Hello group'}).status_code,200);self.assertEqual(b.get(path).json()[0]['body'],'Hello group');self.assertEqual(c.get(path).json()[0]['sender_name'],'groupalice');self.assertEqual(b.get(f'/api/messages/{aid}').json(),[])
  pic=a.post('/api/upload',files={'file':('photo.png',b'test image','image/png')}).json();mid=pic['id'];self.assertGreater(pic['expires_at'],time.time()+86390)
  self.assertEqual(a.post(path,json={'kind':'image','media_id':mid}).status_code,200)
  self.assertEqual(b.get('/api/media/'+mid).status_code,200);self.assertEqual(d.get('/api/media/'+mid).status_code,403)
  self.assertEqual(a.put('/api/profile',json={'name':'groupalice','avatar_id':mid}).status_code,200)
  self.assertEqual(a.post('/api/statuses',json={'media_id':mid}).status_code,200)
  self.assertEqual(b.get('/api/statuses').json()[0]['expires_at'],pic['expires_at'])
  with db() as con:con.execute('UPDATE media SET uploaded=? WHERE id=?',(int(time.time())-86401,mid))
  self.assertEqual(a.get('/api/media/'+mid).status_code,404);self.assertEqual(b.get('/api/media/'+mid).status_code,404);self.assertEqual(b.get('/api/statuses').json(),[])
  cleanup_images();self.assertFalse((MEDIA/mid).exists());self.assertIsNone(a.get('/api/me').json()['avatar_id']);self.assertEqual(b.get(path).json()[-1]['kind'],'expired')
  hdr={'origin':'http://testserver'}
  with TestClient(app) as shared, shared.websocket_connect('/ws',headers=dict(hdr,cookie='hajia_session='+a.cookies.get('hajia_session'))) as wa, shared.websocket_connect('/ws',headers=dict(hdr,cookie='hajia_session='+b.cookies.get('hajia_session'))) as wb, shared.websocket_connect('/ws',headers=dict(hdr,cookie='hajia_session='+c.cookies.get('hajia_session'))) as wc:
   wa.send_json({'type':'group-join','gid':gid,'video':True});self.assertEqual(wa.receive_json()['type'],'group-joined');self.assertEqual(wb.receive_json()['type'],'group-invite');self.assertEqual(wc.receive_json()['type'],'group-invite')
   wb.send_json({'type':'group-join','gid':gid,'video':True});self.assertEqual(wb.receive_json()['peers'],[aid])
   wc.send_json({'type':'group-join','gid':gid,'video':True});self.assertEqual(set(wc.receive_json()['peers']),{aid,bid})
   wb.send_json({'type':'group-offer','gid':gid,'to':aid,'data':{'type':'offer','sdp':'test'}});self.assertEqual(wa.receive_json()['from'],bid)
   wc.send_json({'type':'group-leave','gid':gid});self.assertEqual(wa.receive_json()['type'],'group-left');self.assertEqual(wb.receive_json()['from'],cid)

if __name__=='__main__':unittest.main()
